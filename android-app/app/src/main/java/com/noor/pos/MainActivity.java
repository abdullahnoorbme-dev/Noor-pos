package com.noor.pos;

import android.app.AlertDialog;
import android.content.SharedPreferences;
import android.os.Bundle;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.EditText;

import androidx.appcompat.app.AppCompatActivity;

public class MainActivity extends AppCompatActivity {
    private static final String PREFS = "noor_pos";
    private static final String URL_KEY = "server_url";
    private WebView webView;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        webView = new WebView(this);
        setContentView(webView);

        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setDatabaseEnabled(true);
        settings.setLoadWithOverviewMode(true);
        settings.setUseWideViewPort(true);
        settings.setAllowFileAccess(false);
        webView.setWebViewClient(new WebViewClient());

        SharedPreferences prefs = getSharedPreferences(PREFS, MODE_PRIVATE);
        String url = prefs.getString(URL_KEY, "");
        if (url.isEmpty()) {
            promptForUrl(prefs);
        } else {
            webView.loadUrl(normalizeUrl(url));
        }
    }

    private void promptForUrl(SharedPreferences prefs) {
        EditText input = new EditText(this);
        input.setHint("http://192.168.1.20:5001");
        new AlertDialog.Builder(this)
            .setTitle("NOOR POS server")
            .setMessage("Enter the LAN address shown on the Windows PC.")
            .setView(input)
            .setCancelable(false)
            .setPositiveButton("Connect", (dialog, which) -> {
                String url = normalizeUrl(input.getText().toString().trim());
                prefs.edit().putString(URL_KEY, url).apply();
                webView.loadUrl(url);
            })
            .show();
    }

    private String normalizeUrl(String url) {
        if (!url.isEmpty() && !url.startsWith("http://") && !url.startsWith("https://")) {
            return "http://" + url;
        }
        return url;
    }

    @Override
    public void onBackPressed() {
        if (webView.canGoBack()) webView.goBack();
        else super.onBackPressed();
    }
}
