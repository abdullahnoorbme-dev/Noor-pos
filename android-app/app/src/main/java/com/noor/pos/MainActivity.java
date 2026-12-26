package com.noor.pos;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.DownloadManager;
import android.content.ClipData;
import android.content.Intent;
import android.content.res.AssetManager;
import android.net.Uri;
import android.os.Bundle;
import android.os.Environment;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.CookieManager;
import android.webkit.JavascriptInterface;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;
import android.widget.Toast;

import androidx.core.content.FileProvider;

import com.chaquo.python.PyException;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.NetworkInterface;
import java.util.Enumeration;

public class MainActivity extends Activity {
    private static final int FILE_CHOOSER_REQUEST = 41;
    private static final String APP_URL = "http://127.0.0.1:5001";
    private static final String REMOTE_URL = "remote_url";

    private WebView webView;
    private ProgressBar loading;
    private TextView status;
    private ValueCallback<Uri[]> fileChooserCallback;
    private String phoneLanIp;
    private boolean pageFailed;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        phoneLanIp = getWifiIpv4();

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(0xfff4f7f6);

        LinearLayout toolbar = new LinearLayout(this);
        toolbar.setGravity(Gravity.CENTER_VERTICAL);
        toolbar.setPadding(dp(12), dp(4), dp(8), dp(4));
        TextView title = new TextView(this);
        title.setText("NOOR POS");
        title.setTextColor(0xff0b5c4b);
        title.setTextSize(18);
        title.setTypeface(null, android.graphics.Typeface.BOLD);
        toolbar.addView(title, new LinearLayout.LayoutParams(0, dp(44), 1));
        Button connections = new Button(this);
        connections.setText("Connections");
        connections.setOnClickListener(this::showConnectionMenu);
        toolbar.addView(connections, new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.WRAP_CONTENT, dp(44)
        ));
        Button updates = new Button(this);
        updates.setText("Updates");
        updates.setOnClickListener(v -> checkForUpdates());
        toolbar.addView(updates, new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.WRAP_CONTENT, dp(44)
        ));
        root.addView(toolbar);

        FrameLayout content = new FrameLayout(this);
        webView = new WebView(this);
        loading = new ProgressBar(this);
        status = new TextView(this);
        status.setGravity(Gravity.CENTER);
        status.setPadding(dp(24), dp(24), dp(24), dp(24));
        status.setVisibility(View.GONE);
        content.addView(webView, new FrameLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT
        ));
        FrameLayout.LayoutParams progressParams = new FrameLayout.LayoutParams(
            dp(52), dp(52), Gravity.CENTER
        );
        content.addView(loading, progressParams);
        content.addView(status, new FrameLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT
        ));
        root.addView(content, new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, 0, 1
        ));
        setContentView(root);

        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setDatabaseEnabled(true);
        settings.setLoadWithOverviewMode(true);
        settings.setUseWideViewPort(true);
        settings.setAllowFileAccess(false);
        settings.setSupportMultipleWindows(false);
        settings.setJavaScriptCanOpenWindowsAutomatically(true);
        webView.addJavascriptInterface(new NoorAndroidBridge(), "NoorAndroid");

        webView.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                return handleNavigation(request.getUrl().toString());
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView view, String url) {
                return handleNavigation(url);
            }

            @Override
            public void onPageStarted(WebView view, String url, android.graphics.Bitmap favicon) {
                pageFailed = false;
                status.setVisibility(View.GONE);
                loading.setVisibility(View.VISIBLE);
            }

            @Override
            public void onPageFinished(WebView view, String url) {
                loading.setVisibility(View.GONE);
                if (!pageFailed) status.setVisibility(View.GONE);
            }

            @Override
            public void onReceivedError(
                WebView view, WebResourceRequest request, WebResourceError error
            ) {
                if (request.isForMainFrame()) {
                    pageFailed = true;
                    loading.setVisibility(View.GONE);
                    status.setText("NOOR POS could not load this server.\n\nCheck that the server is running and both devices are on the same Wi-Fi, then tap here to retry.");
                    status.setVisibility(View.VISIBLE);
                    status.setOnClickListener(v -> loadSelectedServer());
                }
            }
        });

        webView.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onShowFileChooser(
                WebView view,
                ValueCallback<Uri[]> callback,
                FileChooserParams params
            ) {
                if (fileChooserCallback != null) fileChooserCallback.onReceiveValue(null);
                fileChooserCallback = callback;
                try {
                    startActivityForResult(params.createIntent(), FILE_CHOOSER_REQUEST);
                    return true;
                } catch (Exception error) {
                    fileChooserCallback = null;
                    callback.onReceiveValue(null);
                    showMessage("Could not open the Android file picker.");
                    return false;
                }
            }
        });

        webView.setDownloadListener((url, userAgent, contentDisposition, mimeType, contentLength) -> {
            try {
                DownloadManager.Request request = new DownloadManager.Request(Uri.parse(url));
                request.setMimeType(mimeType);
                request.addRequestHeader("User-Agent", userAgent);
                String cookies = CookieManager.getInstance().getCookie(url);
                if (cookies != null) request.addRequestHeader("Cookie", cookies);
                request.setNotificationVisibility(
                    DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED
                );
                request.setDestinationInExternalPublicDir(
                    Environment.DIRECTORY_DOWNLOADS,
                    android.webkit.URLUtil.guessFileName(url, contentDisposition, mimeType)
                );
                DownloadManager manager = (DownloadManager) getSystemService(DOWNLOAD_SERVICE);
                if (manager == null) throw new IllegalStateException("Android download service is unavailable.");
                manager.enqueue(request);
                Toast.makeText(this, "Download started", Toast.LENGTH_SHORT).show();
            } catch (Exception error) {
                showMessage("Could not start download: " + error.getMessage());
            }
        });

        String remote = getPreferences(MODE_PRIVATE).getString(REMOTE_URL, "");
        if (!remote.isEmpty()) {
            // Remote mode uses the Windows server; don't also start an unused phone server.
            webView.loadUrl(remote);
        } else {
            startLocalServer();
        }
    }

    private void startLocalServer() {
        loading.setVisibility(View.VISIBLE);
        new Thread(() -> {
            try {
                copyAssetFolder("noor-pos/server", new File(getFilesDir(), "noor-pos/server"));
                if (!Python.isStarted()) {
                    Python.start(new AndroidPlatform(getApplicationContext()));
                }
                Python.getInstance().getModule("noor_android_server")
                    .callAttr("start", getFilesDir().getAbsolutePath(), "0.0.0.0");
                runOnUiThread(() -> {
                    loading.setVisibility(View.GONE);
                    if (getPreferences(MODE_PRIVATE).getString(REMOTE_URL, "").isEmpty()) {
                        loadSelectedServer();
                    }
                });
            } catch (Exception error) {
                runOnUiThread(() -> {
                    loading.setVisibility(View.GONE);
                    showMessage("The phone's NOOR POS server could not start: " + error.getMessage());
                });
            }
        }, "noor-pos-startup").start();
    }


    private void checkForUpdates() {
        showMessage("Checking the official NOOR POS GitHub Releases for updates...");
        new Thread(() -> {
            java.net.HttpURLConnection connection = null;
            try {
                java.net.URL url = new java.net.URL(
                    "https://api.github.com/repos/abdullahnoorbme-dev/Noor-pos/releases/latest"
                );
                connection = (java.net.HttpURLConnection) url.openConnection();
                connection.setRequestMethod("GET");
                connection.setConnectTimeout(7000);
                connection.setReadTimeout(7000);
                connection.setRequestProperty("Accept", "application/vnd.github+json");
                connection.setRequestProperty("User-Agent", "NOOR-POS-Android-Updater");
                if (connection.getResponseCode() != 200) {
                    runOnUiThread(() -> showMessage(
                        "No published stable release was found yet. Check GitHub Releases later."
                    ));
                    return;
                }
                java.io.ByteArrayOutputStream bytes = new java.io.ByteArrayOutputStream();
                try (InputStream input = connection.getInputStream()) {
                    byte[] buffer = new byte[4096];
                    int count;
                    while ((count = input.read(buffer)) != -1) bytes.write(buffer, 0, count);
                }
                org.json.JSONObject release = new org.json.JSONObject(
                    bytes.toString(java.nio.charset.StandardCharsets.UTF_8.name())
                );
                String latest = release.optString("tag_name", "").replaceFirst("^[vV]", "");
                String current = getPackageManager().getPackageInfo(getPackageName(), 0).versionName;
                org.json.JSONArray assets = release.optJSONArray("assets");
                String apkUrl = "";
                if (assets != null) for (int i = 0; i < assets.length(); i++) {
                    org.json.JSONObject asset = assets.optJSONObject(i);
                    if (asset != null && "NOOR_POS_Android.apk".equalsIgnoreCase(asset.optString("name"))) {
                        apkUrl = asset.optString("browser_download_url", "");
                        break;
                    }
                }
                if (latest.isEmpty() || apkUrl.isEmpty()) throw new IOException("Latest release does not contain the Android APK.");
                final String downloadUrl = apkUrl;
                boolean newer = compareVersions(latest, current) > 0;
                runOnUiThread(() -> new AlertDialog.Builder(MainActivity.this)
                    .setTitle(newer ? "NOOR POS update available" : "NOOR POS is up to date")
                    .setMessage(newer
                        ? "Installed version: " + publicVersionForDisplay(current) + "\nLatest version: " + latest
                            + "\n\nDownload the APK to Downloads. Android will ask you to confirm installation from the download notification. Back up your POS data first."
                        : "Installed version " + current + " is the latest published release.")
                    .setPositiveButton(newer ? "Download update" : "OK", (dialog, which) -> {
                        if (newer) {
                            try {
                                DownloadManager.Request request = new DownloadManager.Request(Uri.parse(downloadUrl));
                                request.setMimeType("application/vnd.android.package-archive");
                                request.setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED);
                                request.setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, "NOOR_POS_Android.apk");
                                DownloadManager manager = (DownloadManager) getSystemService(DOWNLOAD_SERVICE);
                                if (manager == null) throw new IOException("Android download service unavailable.");
                                manager.enqueue(request);
                                showMessage("APK download started. Open the completed download notification to install; Android will ask you to approve it.");
                            } catch (Exception error) {
                                showMessage("Could not download update: " + error.getMessage());
                            }
                        }
                    })
                    .setNegativeButton(newer ? "Later" : "Close", null)
                    .show());
            } catch (Exception error) {
                runOnUiThread(() -> showMessage(
                    "Could not check updates. Check your internet connection and try again."
                ));
            } finally {
                if (connection != null) connection.disconnect();
            }
        }, "noor-pos-update-check").start();
    }

    private String releaseVersionForComparison(String tag) {
        // Public tags 1.01, 1.02 ... correspond to internal 2.0.1, 2.0.2 ...
        if (tag.matches("1\\.\\d{2}")) {
            try { return "2.0." + Integer.parseInt(tag.substring(2)); }
            catch (NumberFormatException ignored) { return tag; }
        }
        return tag;
    }

    private String publicVersionForDisplay(String internalVersion) {
        if (internalVersion != null && internalVersion.matches("2\\.0\\.\\d+")) {
            try {
                int patch = Integer.parseInt(internalVersion.substring(internalVersion.lastIndexOf('.') + 1));
                return String.format(java.util.Locale.US, "1.%02d", patch);
            } catch (NumberFormatException ignored) {
                return internalVersion;
            }
        }
        return internalVersion == null ? "Unknown" : internalVersion;
    }

    private int compareVersions(String left, String right) {
        left = releaseVersionForComparison(left);
        String[] a = left.split("[.-]");
        String[] b = right.split("[.-]");
        for (int i = 0; i < Math.max(a.length, b.length); i++) {
            int x = i < a.length ? parseVersionPart(a[i]) : 0;
            int y = i < b.length ? parseVersionPart(b[i]) : 0;
            if (x != y) return Integer.compare(x, y);
        }
        return 0;
    }

    private int parseVersionPart(String value) {
        try { return Integer.parseInt(value); } catch (NumberFormatException ignored) { return 0; }
    }

    private void showConnectionMenu(View anchor) {
        android.widget.PopupMenu menu = new android.widget.PopupMenu(this, anchor);
        menu.getMenu().add("Use this phone (offline)");
        menu.getMenu().add("Connect to Windows PC");
        menu.getMenu().add("Show this phone's LAN address");
        menu.setOnMenuItemClickListener(item -> {
            String label = item.getTitle().toString();
            if (label.startsWith("Use this phone")) {
                getPreferences(MODE_PRIVATE).edit().remove(REMOTE_URL).apply();
                startLocalServer();
                return true;
            }
            if (label.equals("Connect to Windows PC")) {
                promptForWindowsAddress();
                return true;
            }
            showPhoneLanAddress();
            return true;
        });
        menu.show();
    }

    private void promptForWindowsAddress() {
        EditText input = new EditText(this);
        input.setSingleLine(true);
        input.setInputType(android.text.InputType.TYPE_CLASS_TEXT | android.text.InputType.TYPE_TEXT_VARIATION_URI);
        input.setHint("http://192.168.1.20:5001");
        String oldUrl = getPreferences(MODE_PRIVATE).getString(REMOTE_URL, "");
        if (!oldUrl.isEmpty()) input.setText(oldUrl);
        new AlertDialog.Builder(this)
            .setTitle("Connect to Windows NOOR POS")
            .setMessage("Enter the Windows PC address from Tools → Mobile Access. The PC must be running NOOR POS on the same Wi-Fi.")
            .setView(input)
            .setNegativeButton("Cancel", null)
            .setPositiveButton("Connect", (dialog, which) -> {
                String address = normalizeServerAddress(input.getText().toString());
                if (address == null) {
                    showMessage("Enter a valid local server address, such as http://192.168.1.20:5001.");
                    return;
                }
                getPreferences(MODE_PRIVATE).edit().putString(REMOTE_URL, address).apply();
                loadSelectedServer();
            })
            .show();
    }

    private String normalizeServerAddress(String value) {
        String address = value.trim();
        if (address.isEmpty()) return null;
        if (!address.startsWith("http://") && !address.startsWith("https://")) {
            address = "http://" + address;
        }
        Uri uri = Uri.parse(address);
        if ((!"http".equals(uri.getScheme()) && !"https".equals(uri.getScheme())) ||
            uri.getHost() == null || uri.getUserInfo() != null ||
            (uri.getPath() != null && !uri.getPath().isEmpty() && !"/".equals(uri.getPath()))) {
            return null;
        }
        int port = uri.getPort();
        if (port == -1) port = 5001;
        if (port < 1 || port > 65535) return null;
        return uri.getScheme() + "://" + uri.getHost() + ":" + port;
    }

    private void loadSelectedServer() {
        String remote = getPreferences(MODE_PRIVATE).getString(REMOTE_URL, "");
        webView.loadUrl(remote.isEmpty() ? APP_URL : remote);
    }

    private void showPhoneLanAddress() {
        phoneLanIp = getWifiIpv4();
        String message = phoneLanIp.isEmpty()
            ? "No Wi-Fi IPv4 address is available. Connect this phone to Wi-Fi and try again."
            : "On a computer connected to this phone's Wi-Fi, open:\n\nhttp://" + phoneLanIp + ":5001\n\nSign in with the phone's NOOR POS account. Phone and Windows databases remain separate.";
        new AlertDialog.Builder(this)
            .setTitle("This phone's NOOR POS server")
            .setMessage(message)
            .setPositiveButton("OK", null)
            .show();
    }

    private String getWifiIpv4() {
        try {
            Enumeration<NetworkInterface> interfaces = NetworkInterface.getNetworkInterfaces();
            while (interfaces.hasMoreElements()) {
                NetworkInterface network = interfaces.nextElement();
                if (!network.isUp() || network.isLoopback()) continue;
                String name = network.getName().toLowerCase();
                if (!name.startsWith("wlan") && !name.startsWith("wifi")) continue;
                Enumeration<java.net.InetAddress> addresses = network.getInetAddresses();
                while (addresses.hasMoreElements()) {
                    java.net.InetAddress address = addresses.nextElement();
                    if (address instanceof java.net.Inet4Address && address.isSiteLocalAddress()) {
                        return address.getHostAddress();
                    }
                }
            }
        } catch (Exception ignored) {
            // Wi-Fi may not be connected yet.
        }
        return "";
    }

    private boolean handleNavigation(String rawUrl) {
        Uri uri = Uri.parse(rawUrl);
        String scheme = uri.getScheme() == null ? "" : uri.getScheme().toLowerCase();
        if ("http".equals(scheme) || "https".equals(scheme)) {
            String current = webView.getUrl();
            Uri currentUri = current == null ? null : Uri.parse(current);
            if (currentUri != null && uri.getHost() != null &&
                uri.getHost().equalsIgnoreCase(currentUri.getHost()) &&
                uri.getPort() == currentUri.getPort() &&
                scheme.equals(currentUri.getScheme())) {
                return false;
            }
            try {
                startActivity(new Intent(Intent.ACTION_VIEW, uri));
            } catch (Exception error) {
                showMessage("No browser or app can open this link.");
            }
            return true;
        }
        if ("whatsapp".equals(scheme) || "tel".equals(scheme) || "mailto".equals(scheme)) {
            try {
                startActivity(new Intent(Intent.ACTION_VIEW, uri));
            } catch (Exception error) {
                showMessage("No installed app can open this link.");
            }
            return true;
        }
        return true;
    }

    private void openWhatsApp(String phone, String text) {
        try {
            Uri uri = Uri.parse("whatsapp://send")
                .buildUpon()
                .appendQueryParameter("phone", phone)
                .appendQueryParameter("text", text)
                .build();
            startActivity(new Intent(Intent.ACTION_VIEW, uri));
        } catch (Exception error) {
            shareTextFallback(text);
        }
    }

    private void shareTextFallback(String text) {
        Intent share = new Intent(Intent.ACTION_SEND);
        share.setType("text/plain");
        share.putExtra(Intent.EXTRA_TEXT, text);
        startActivity(Intent.createChooser(share, "Share NOOR POS message"));
    }

    private void shareImage(String dataUrl, String caption) {
        try {
            int comma = dataUrl.indexOf(',');
            if (!dataUrl.startsWith("data:image/png;base64,") || comma < 0) {
                throw new IllegalArgumentException("The generated image format is invalid.");
            }
            byte[] image = android.util.Base64.decode(
                dataUrl.substring(comma + 1), android.util.Base64.DEFAULT
            );
            if (image.length == 0 || image.length > 12 * 1024 * 1024) {
                throw new IllegalArgumentException("The image is empty or too large to share.");
            }
            File directory = new File(getCacheDir(), "shared");
            if (!directory.exists() && !directory.mkdirs()) {
                throw new IOException("Could not create temporary share file.");
            }
            File file = new File(directory, "noor-pos-share.png");
            try (FileOutputStream output = new FileOutputStream(file)) {
                output.write(image);
            }
            Uri contentUri = FileProvider.getUriForFile(
                this, "com.noor.pos.fileprovider", file
            );
            Intent share = new Intent(Intent.ACTION_SEND);
            share.setType("image/png");
            share.putExtra(Intent.EXTRA_STREAM, contentUri);
            if (caption != null && !caption.isEmpty()) share.putExtra(Intent.EXTRA_TEXT, caption);
            share.setClipData(ClipData.newUri(getContentResolver(), "NOOR POS image", contentUri));
            share.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            Intent target = share;
            String whatsappPackage = getPackageManager().getLaunchIntentForPackage("com.whatsapp") != null
                ? "com.whatsapp"
                : getPackageManager().getLaunchIntentForPackage("com.whatsapp.w4b") != null
                    ? "com.whatsapp.w4b"
                    : null;
            if (whatsappPackage != null) {
                share.setPackage(whatsappPackage);
            } else {
                target = Intent.createChooser(share, "Share NOOR POS image");
            }
            startActivity(target);
        } catch (Exception error) {
            showMessage("Could not share image: " + error.getMessage());
        }
    }

    private void showMessage(String message) {
        runOnUiThread(() -> new AlertDialog.Builder(this)
            .setTitle("NOOR POS")
            .setMessage(message)
            .setPositiveButton("OK", null)
            .show());
    }

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }

    private void copyAssetFolder(String assetPath, File destination) throws IOException {
        AssetManager assets = getAssets();
        String[] children = assets.list(assetPath);
        if (children == null || children.length == 0) {
            File parent = destination.getParentFile();
            if (parent != null && !parent.exists() && !parent.mkdirs()) {
                throw new IOException("Could not create NOOR POS application folder.");
            }
            try (InputStream input = assets.open(assetPath);
                 FileOutputStream output = new FileOutputStream(destination)) {
                byte[] buffer = new byte[16384];
                int count;
                while ((count = input.read(buffer)) != -1) output.write(buffer, 0, count);
            }
            return;
        }
        if (!destination.exists() && !destination.mkdirs()) {
            throw new IOException("Could not create NOOR POS application folder.");
        }
        for (String child : children) {
            copyAssetFolder(assetPath + "/" + child, new File(destination, child));
        }
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == FILE_CHOOSER_REQUEST && fileChooserCallback != null) {
            Uri[] result = null;
            if (resultCode == RESULT_OK && data != null) {
                if (data.getClipData() != null) {
                    int count = data.getClipData().getItemCount();
                    result = new Uri[count];
                    for (int i = 0; i < count; i++) result[i] = data.getClipData().getItemAt(i).getUri();
                } else if (data.getData() != null) {
                    result = new Uri[] { data.getData() };
                }
            }
            fileChooserCallback.onReceiveValue(result);
            fileChooserCallback = null;
        }
    }

    @Override
    public void onBackPressed() {
        if (webView.canGoBack()) webView.goBack();
        else super.onBackPressed();
    }

    @Override
    protected void onDestroy() {
        if (fileChooserCallback != null) {
            fileChooserCallback.onReceiveValue(null);
            fileChooserCallback = null;
        }
        if (isFinishing() && Python.isStarted()) {
            new Thread(() -> {
                try {
                    Python.getInstance().getModule("noor_android_server").callAttr("stop");
                } catch (PyException ignored) {
                    // The runtime may already be shutting down.
                }
            }, "noor-pos-shutdown").start();
        }
        if (webView != null) webView.destroy();
        super.onDestroy();
    }

    private final class NoorAndroidBridge {
        @JavascriptInterface
        public void shareWhatsAppText(String phone, String text) {
            runOnUiThread(() -> openWhatsApp(phone, text));
        }

        @JavascriptInterface
        public void shareImage(String dataUrl, String caption) {
            runOnUiThread(() -> MainActivity.this.shareImage(dataUrl, caption));
        }
    }
}
