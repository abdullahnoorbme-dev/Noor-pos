"""POS side of the website link: push catalogue, pull orders, send an order to the till."""
import json, urllib.request, urllib.error, uuid
from flask import request, redirect, url_for, flash, render_template, g

def register(n):
    app, Q, Q1, X, perm, setting, today = (n[k] for k in ("app", "Q", "Q1", "X", "perm_required", "setting", "today"))
    with app.app_context():
        X("CREATE TABLE IF NOT EXISTS web_orders(remote_id TEXT PRIMARY KEY, body TEXT, status TEXT DEFAULT 'New', created TEXT)")

    def items():
        out = []
        for r in Q("""SELECT i.*, COALESCE((SELECT SUM(w.qty) FROM warehouse_stock w JOIN batches b ON b.id=w.batch_id
                WHERE b.item_id=i.id AND w.warehouse_id=? AND (b.expiry IS NULL OR b.expiry>=?)),0) stock
                FROM items i WHERE i.active=1 AND COALESCE(i.rx,0)=0 AND COALESCE(i.controlled,0)=0""", n["main_warehouse_id"](), today()):
            d = Q1("SELECT discount_pct p FROM item_discounts WHERE item_id=? AND active=1 AND (COALESCE(start_date,'')='' OR start_date<=?) AND (COALESCE(end_date,'')='' OR end_date>=?) ORDER BY id DESC LIMIT 1", r["id"], today(), today())
            out.append(dict(r, price=n["r2"](r["price"] * (1 - (d["p"] if d else 0) / 100))))
        return out

    def call(path, data=None):
        base = setting("web_url").strip().rstrip("/").split("#", 1)[0]
        req = urllib.request.Request(base + path, None if data is None else json.dumps(data).encode(),
                                     {"X-Key": setting("web_key"), "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.load(r)

    @app.route("/web-orders", methods=["GET", "POST"])
    @perm("pos.sell")
    def web_orders():
        f = request.form
        if request.method == "POST":
            if f.get("save") and g.user["role"] == "Admin":
                u = f.get("url", "").strip().rstrip("/")
                if not u.startswith(("https://", "http://127.0.0.1")): raise n["ApiError"]("The address must start with https://")
                for k, v in (("web_url", u), ("web_key", f.get("key", "").strip() or setting("web_key"))):
                    X("INSERT OR REPLACE INTO settings VALUES(?,?)", k, v)
            elif f.get("sync"):
                try:
                    # Check URL/key before sending the full catalogue; health endpoint is authenticated.
                    health = call("/api/health")
                    if not health.get("ok"):
                        raise n["ApiError"]("Website health check failed. Verify the website URL and matching SHOP_KEY.")
                    catalogue_items = items()
                    # Send small chunks so large pharmacy catalogues do not exceed web-server body limits.
                    payload_items = [dict(id=i["id"], name=i["name"], generic=i["generic"] or "", price=i["price"], available=int(i["stock"] > 0)) for i in catalogue_items]
                    sync_id = uuid.uuid4().hex
                    chunk_size = 250
                    chunks = [payload_items[i:i + chunk_size] for i in range(0, len(payload_items), chunk_size)] or [[]]
                    for index, chunk in enumerate(chunks):
                        call("/api/catalogue", dict(sync_id=sync_id, items=chunk, final=(index == len(chunks) - 1), first=(index == 0)))
                    new = call("/api/orders")
                    for o in new:
                        X("INSERT OR IGNORE INTO web_orders(remote_id,body,created) VALUES(?,?,?)", o["id"], json.dumps(o), n["now"]())
                    call("/api/ack", [o["id"] for o in new])
                    flash("Website catalogue synced: %d products. Website previously had %d. %d new order(s)." % (len(catalogue_items), health.get("catalogue_count", 0), len(new)), "ok")
                except urllib.error.HTTPError as e:
                    detail = "HTTP %s from website" % e.code
                    if e.code == 403: detail += " (API key rejected; website SHOP_KEY must match Noor POS Web Key)"
                    elif e.code == 404: detail += " (API endpoint missing; wrong URL or old website version)"
                    raise n["ApiError"]("Website sync failed: " + detail)
                except urllib.error.URLError as e:
                    raise n["ApiError"]("Website sync failed: cannot connect to %s (%s). Start the website server and check its URL/port." % (setting("web_url"), e.reason))
                except (TimeoutError, OSError) as e:
                    raise n["ApiError"]("Website sync failed: %s: %s" % (type(e).__name__, str(e)[:220]))
                except (ValueError, KeyError) as e:
                    raise n["ApiError"]("Website sync failed: invalid response (%s). Check that the patient website is running the matching Noor version." % str(e)[:180])
            elif f.get("till") or f.get("reject"):
                rid = f.get("till") or f.get("reject")
                with n["tx"]():
                    o = Q1("SELECT * FROM web_orders WHERE remote_id=? AND status='New'", rid)
                    if not o: raise n["ApiError"]("This order was already handled.")
                    body, stock = json.loads(o["body"]), {i["id"]: i for i in items()}
                    arrange_ids = set(body.get("arrange_items", []))
                    if f.get("till"):
                        lines = []
                        for iid, qty in body["lines"]:
                            i = stock.get(iid)
                            if not i: raise n["ApiError"]("An ordered medicine is no longer sold online. Call the customer.")
                            if iid in arrange_ids or float(i.get("stock") or 0) <= 0:
                                continue  # arrangement requests stay with pharmacy staff; do not make a zero-stock till sale
                            lines.append(dict(id=iid, code=i["code"] or "", barcode=i["barcode"] or "", name=i["name"], generic=i["generic"] or "", unit=i["unit"] or "pcs",
                                price=i["price"], listPrice=i["price"], packSize=max(1, i["pack_size"] or 1), packQty=0, looseQty=qty, discountPct=0, stock=i["stock"]))
                        status = "At till + arrange" if arrange_ids else "At till"
                        if not lines:
                            status = "Arrange requested"
                        X("UPDATE web_orders SET status=? WHERE remote_id=?", status, rid)
                        if lines:
                            hold = dict(patient="%s %s" % (body["name"], body["phone"]), paid="0", method="cash", invoiceType="Cash Sale", warehouse=str(n["main_warehouse_id"]()), lines=lines)
                            hid = X("INSERT INTO held_sales(held_no,created_at,updated_at,user_id,payload_json,status) VALUES(NULL,?,?,?,?,'Held')", n["now"](), n["now"](), g.user["id"], json.dumps(hold)).lastrowid
                            X("UPDATE held_sales SET held_no=? WHERE id=?", "H%06d" % hid, hid)
                    else:
                        X("UPDATE web_orders SET status=? WHERE remote_id=?", "Rejected", rid)
                if f.get("till") and lines: return redirect("/pos?held=%d" % hid)
                if f.get("till"): flash("Out-of-stock request saved for pharmacy arrangement. No zero-stock sale was opened.", "ok")
            return redirect(url_for("web_orders"))
        names = {r["id"]: r["name"] for r in Q("SELECT id,name FROM items")}
        orders = [dict(json.loads(r["body"]), rid=r["remote_id"], status=r["status"], created=r["created"]) for r in Q("SELECT * FROM web_orders ORDER BY status<>'New', created DESC LIMIT 100")]
        return render_template("web_orders.html", orders=orders, names=names, url=setting("web_url"))
