"""Patient care tools: refill reminders, pickup/delivery queue, usage-based reorder."""
import csv, datetime as dt, io, math, re
from urllib.parse import quote
from flask import Response, request, render_template, redirect, url_for, flash

def wa(phone, msg):
    d = re.sub(r"\D", "", phone or "")
    if d.startswith("00"): d = d[2:]
    if d.startswith("0"): d = "92" + d[1:]
    if len(d) == 10 and d.startswith("3"): d = "92" + d
    return "https://wa.me/%s?text=%s" % (d, quote(msg)) if re.fullmatch(r"92\d{10}", d) else ""

def register(n):
    app, Q, Q1, X, has, perm = (n[k] for k in ("app", "Q", "Q1", "X", "has", "perm_required"))
    with app.app_context():
        X("CREATE TABLE IF NOT EXISTS care_refills(id INTEGER PRIMARY KEY, party_id INTEGER, item_id INTEGER, days INTEGER, start TEXT, active INTEGER DEFAULT 1)")
        X("CREATE TABLE IF NOT EXISTS care_pickups(id INTEGER PRIMARY KEY, party_id INTEGER, details TEXT, mode TEXT, status TEXT DEFAULT 'Preparing', created TEXT, closed TEXT, received_by TEXT)")

        X("CREATE TABLE IF NOT EXISTS care_sync(refill_id INTEGER PRIMARY KEY, due TEXT, basis TEXT)")
        X("CREATE TABLE IF NOT EXISTS care_signs(pickup_id INTEGER PRIMARY KEY, image TEXT)")
        X("CREATE TABLE IF NOT EXISTS care_points(id INTEGER PRIMARY KEY, party_id INTEGER, points INTEGER, ts TEXT)")

    def balances():
        return Q('''SELECT * FROM (SELECT p.id,p.name,p.phone,
          CAST(MAX(0,COALESCE((SELECT SUM(total) FROM sales WHERE party_id=p.id AND COALESCE(status,'')<>'voided'),0)
           -COALESCE((SELECT SUM(r.total) FROM sale_returns r JOIN sales s ON s.id=r.sale_id WHERE s.party_id=p.id AND COALESCE(s.status,'')<>'voided'),0))/100 AS INTEGER)
          -COALESCE((SELECT SUM(points) FROM care_points WHERE party_id=p.id),0) points
          FROM parties p WHERE p.active=1 AND p.kind IN %s) WHERE points<>0 ORDER BY points DESC''' % kinds())

    @app.route("/care/points", methods=["GET", "POST"])
    @perm("pos.sell")
    def care_points():
        if request.method == "POST":
            pid = person(request.form.get("party_id")); pts = int(n["num"](request.form.get("points"), 0))
            with n["tx"]():
                have = next((r["points"] for r in balances() if r["id"] == pid), 0)
                if not 0 < pts <= have: raise n["ApiError"]("Enter between 1 and the available %d points." % max(0, have))
                X("INSERT INTO care_points(party_id,points,ts) VALUES(?,?,?)", pid, pts, n["now"]())
                n["audit"]("loyalty redeemed", "party %d: %d points" % (pid, pts))
            flash("Redeemed %d points. Give Rs %d off at the till." % (pts, pts), "ok")
            return redirect(url_for("care_points"))
        return render_template("care.html", tab="points", rows=balances(), people=people())

    @app.route("/care/birthdays")
    @perm("clinical.view")
    def care_birthdays():
        rows, t = [], dt.date.today()
        for r in Q("SELECT p.name,p.phone,d.dob FROM patient_details d JOIN parties p ON p.id=d.party_id WHERE p.active=1 AND d.dob<>''"):
            try: b = dt.date.fromisoformat(r["dob"])
            except (TypeError, ValueError): continue
            def on(y):
                try: return b.replace(year=y)
                except ValueError: return dt.date(y, 2, 28)
            nxt = on(t.year) if on(t.year) >= t else on(t.year + 1)
            if (nxt - t).days <= 14:
                rows.append(dict(r, date=nxt.isoformat(), left=(nxt - t).days, link=wa(r["phone"], "Happy birthday %s! Best wishes from %s." % (r["name"], shop()))))
        return render_template("care.html", tab="birthdays", rows=sorted(rows, key=lambda r: r["left"]))

    @app.route("/care/generics", methods=["GET", "POST"])
    @perm("items.edit")
    def care_generics():
        missing = "SELECT id,name FROM items WHERE active=1 AND TRIM(COALESCE(generic,''))='' ORDER BY name"
        if request.method == "POST":
            f = request.files.get("file")
            try:
                data = list(csv.DictReader(io.StringIO(f.read(2000000).decode("utf-8-sig")))) if f else []
            except (UnicodeDecodeError, csv.Error): data = []
            if not data or not {"id", "generic"} <= set(data[0]): raise n["ApiError"]("Upload the downloaded list, saved as CSV UTF-8.")
            done = 0
            with n["tx"]():
                for r in data:
                    g = (r.get("generic") or "").strip()[:180]
                    if g and (r.get("id") or "").isdigit():
                        done += X("UPDATE items SET generic=? WHERE id=? AND TRIM(COALESCE(generic,''))=''", g, int(r["id"])).rowcount
                n["audit"]("generic names imported", "%d items" % done)
            flash("Added generic names to %d medicines." % done, "ok")
            return redirect(url_for("care_generics"))
        if request.args.get("download"):
            out = io.StringIO(); w = csv.writer(out); w.writerow(["id", "name", "generic"])
            for r in Q(missing):
                w.writerow([r["id"], "'" + r["name"] if r["name"][:1] in "=+-@" else r["name"], ""])
            return Response("\ufeff" + out.getvalue(), mimetype="text/csv", headers={"Content-Disposition": "attachment; filename=missing-generics.csv"})
        return render_template("care.html", tab="generics", rows=Q(missing))

    def kinds():
        return "('customer','both','patient')" if has("clinical.view") else "('customer','both')"

    def people():
        return Q("SELECT id,name FROM parties WHERE active=1 AND kind IN %s ORDER BY name" % kinds())

    def person(pid):
        p = Q1("SELECT id FROM parties WHERE id=? AND active=1 AND kind IN %s" % kinds(), pid)
        if not p: raise n["ApiError"]("Choose a customer from the list.")
        return p["id"]

    def shop():
        return n["setting"]("shop_name") or "our pharmacy"

    def basis(r):
        s = Q1("""SELECT MAX(s.date) d FROM sales s JOIN sale_lines l ON l.sale_id=s.id WHERE s.party_id=? AND l.item_id=?
              AND l.qty>l.returned_qty AND COALESCE(s.status,'')<>'voided'""", r["party_id"], r["item_id"])["d"]
        return max(r["start"], s or "")

    @app.route("/care/refills", methods=["GET", "POST"])
    @perm("pos.sell")
    def care_refills():
        f = request.form
        if request.method == "POST":
            if f.get("sync"):
                pid = person(f.get("party_id"))
                try: day = dt.date.fromisoformat(f.get("sync_date", ""))
                except ValueError: raise n["ApiError"]("Choose the sync date.")
                if day < dt.date.today(): raise n["ApiError"]("The sync date cannot be in the past.")
                for r in Q("SELECT * FROM care_refills WHERE active=1 AND party_id=?", pid):
                    X("INSERT OR REPLACE INTO care_sync VALUES(?,?,?)", r["id"], day.isoformat(), basis(r))
            elif f.get("stop"):
                X("UPDATE care_refills SET active=0 WHERE id=?", f["stop"])
            else:
                item = Q1("SELECT id FROM items WHERE active=1 AND name=?", f.get("item", "").strip())
                days = int(n["num"](f.get("days"), 0))
                if not item or not 1 <= days <= 365:
                    raise n["ApiError"]("Choose a medicine from the list and enter 1 to 365 days.")
                try: start = dt.date.fromisoformat(f.get("start") or n["today"]()).isoformat()
                except ValueError: raise n["ApiError"]("Enter a valid date.")
                X("INSERT INTO care_refills(party_id,item_id,days,start) VALUES(?,?,?,?)", person(f.get("party_id")), item["id"], days, start)
            n["audit"]("refill reminder updated")
            flash("Saved.", "ok")
            return redirect(url_for("care_refills"))
        rows = []
        for r in Q("""SELECT c.*, p.name patient, p.phone, i.name item,
              (SELECT MAX(s.date) FROM sales s JOIN sale_lines l ON l.sale_id=s.id WHERE s.party_id=c.party_id AND l.item_id=c.item_id
               AND l.qty>l.returned_qty AND COALESCE(s.status,'')<>'voided') sold
              FROM care_refills c JOIN parties p ON p.id=c.party_id JOIN items i ON i.id=c.item_id WHERE c.active=1 AND p.kind IN %s""" % kinds()):
            due = dt.date.fromisoformat(max(r["start"], r["sold"] or "")) + dt.timedelta(days=r["days"])
            sync = Q1("SELECT * FROM care_sync WHERE refill_id=?", r["id"])
            if sync and sync["basis"] == basis(r): due = dt.date.fromisoformat(sync["due"])
            left = (due - dt.date.today()).days
            rows.append(dict(r, due=due.isoformat(), left=left, link=wa(r["phone"], "Assalam o alaikum %s, your refill at %s is due on %s. Please reply to confirm." % (r["patient"], shop(), due.strftime("%d %b")))))
        rows.sort(key=lambda r: r["left"])
        return render_template("care.html", tab="refills", rows=rows, people=people(), items=Q("SELECT name FROM items WHERE active=1 ORDER BY name"))

    @app.route("/care/pickups", methods=["GET", "POST"])
    @perm("pos.sell")
    def care_pickups():
        f = request.form
        if request.method == "POST":
            if f.get("ready"):
                X("UPDATE care_pickups SET status='Ready' WHERE id=? AND status='Preparing'", f["ready"])
            elif f.get("done"):
                who = f.get("received_by", "").strip()[:80]
                if not who: raise n["ApiError"]("Enter who received the order.")
                img = f.get("signature", "")
                if img and (len(img) > 200000 or not re.fullmatch(r"data:image/png;base64,[A-Za-z0-9+/=]+", img)):
                    raise n["ApiError"]("Signature could not be read. Clear it and sign again.")
                with n["tx"]():
                    cur = X("UPDATE care_pickups SET status='Completed', closed=?, received_by=? WHERE id=? AND status='Ready'", n["now"](), who, f["done"])
                    if img and cur.rowcount: X("INSERT OR REPLACE INTO care_signs VALUES(?,?)", f["done"], img)
            else:
                details = f.get("details", "").strip()[:300]
                if not details: raise n["ApiError"]("Describe the order.")
                X("INSERT INTO care_pickups(party_id,details,mode,created) VALUES(?,?,?,?)", person(f.get("party_id")), details,
                  "Delivery" if f.get("mode") == "Delivery" else "Pickup", n["now"]())
            n["audit"]("pickup queue updated")
            return redirect(url_for("care_pickups"))
        rows = [dict(r, link=wa(r["phone"], "Assalam o alaikum %s, your order at %s is ready." % (r["patient"], shop()))) for r in
                Q("SELECT c.*, p.name patient, p.phone, p.address, g.image FROM care_pickups c LEFT JOIN care_signs g ON g.pickup_id=c.id JOIN parties p ON p.id=c.party_id WHERE p.kind IN %s ORDER BY c.status='Completed', c.id DESC LIMIT 200" % kinds())]
        return render_template("care.html", tab="pickups", rows=rows, people=people())

    @app.route("/care/reorder")
    @perm("purchase.view")
    def care_reorder():
        cover = max(1, min(180, request.args.get("cover", 15, type=int)))
        since = (dt.date.today() - dt.timedelta(days=29)).isoformat()
        rows = []
        for r in Q("""SELECT i.name, i.reorder,
              COALESCE((SELECT SUM(l.qty-l.returned_qty) FROM sale_lines l JOIN sales s ON s.id=l.sale_id WHERE l.item_id=i.id AND s.date>=? AND COALESCE(s.status,'')<>'voided'),0) used,
              COALESCE((SELECT SUM(w.qty) FROM warehouse_stock w JOIN batches b ON b.id=w.batch_id WHERE b.item_id=i.id AND (b.expiry IS NULL OR b.expiry>=?)),0) stock
              FROM items i WHERE i.active=1""", since, n["today"]()):
            need = math.ceil(r["used"] / 30 * cover + (r["reorder"] or 0) - r["stock"])
            if need > 0: rows.append(dict(r, need=need))
        rows.sort(key=lambda r: -r["need"])
        return render_template("care.html", tab="reorder", rows=rows, cover=cover)
