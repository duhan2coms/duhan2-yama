package com.yama.remote;

import android.app.Activity;
import android.content.Intent;
import android.content.SharedPreferences;
import android.net.Uri;
import android.graphics.Color;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowManager;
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
import android.widget.TextView;
import android.widget.Toast;

/** Yama kabuğu: PC'deki Yama sayfasını uygulama içinde açar (HTTP uyarısı çıkmaz). */
public class MainActivity extends Activity {
    private WebView web;
    private LinearLayout form;
    private EditText addr;
    private SharedPreferences prefs;
    private ValueCallback<Uri[]> fileCb;
    private static final int PICK = 1001;
    private static final String DEFAULT_ADDR = "100.121.10.110:8080";

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        prefs = getSharedPreferences("yama", MODE_PRIVATE);

        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(Color.parseColor("#0f1115"));

        web = new WebView(this);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setSupportZoom(false);
        web.setBackgroundColor(Color.parseColor("#0f1115"));
        web.setWebViewClient(new WebViewClient() {
            @Override
            public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError e) {
                if (r.isForMainFrame()) {
                    Toast.makeText(MainActivity.this,
                            "Bağlanılamadı. Tailscale açık mı, PC'de Yama çalışıyor mu?",
                            Toast.LENGTH_LONG).show();
                    showForm();
                }
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> cb, FileChooserParams p) {
                if (fileCb != null) fileCb.onReceiveValue(null);
                fileCb = cb;
                Intent i = new Intent(Intent.ACTION_GET_CONTENT);
                i.addCategory(Intent.CATEGORY_OPENABLE);
                i.setType("*/*");
                try {
                    startActivityForResult(Intent.createChooser(i, "Dosya seç"), PICK);
                } catch (Exception e) {
                    fileCb = null;
                    return false;
                }
                return true;
            }
        });
        web.setVisibility(View.GONE);
        root.addView(web, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));

        form = new LinearLayout(this);
        form.setOrientation(LinearLayout.VERTICAL);
        form.setGravity(Gravity.CENTER);
        int pad = (int) (24 * getResources().getDisplayMetrics().density);
        form.setPadding(pad, pad, pad, pad);

        TextView title = new TextView(this);
        title.setText("Yama");
        title.setTextColor(Color.WHITE);
        title.setTextSize(28);
        form.addView(title);

        addr = new EditText(this);
        addr.setHint("PC adresi (örn. 100.121.10.110:8080)");
        addr.setHintTextColor(Color.GRAY);
        addr.setTextColor(Color.WHITE);
        addr.setSingleLine(true);
        addr.setText(prefs.getString("addr", DEFAULT_ADDR));
        form.addView(addr, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        Button go = new Button(this);
        go.setText("Bağlan");
        go.setOnClickListener(v -> connect());
        form.addView(go, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        root.addView(form, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        setContentView(root);
    }

    private void connect() {
        String a = addr.getText().toString().trim();
        if (a.isEmpty()) return;
        prefs.edit().putString("addr", a).apply();
        if (!a.startsWith("http://") && !a.startsWith("https://")) a = "http://" + a;
        form.setVisibility(View.GONE);
        web.setVisibility(View.VISIBLE);
        web.loadUrl(a);
        web.requestFocus();
    }

    private void showForm() {
        web.loadUrl("about:blank");
        web.setVisibility(View.GONE);
        form.setVisibility(View.VISIBLE);
    }

    @Override
    protected void onActivityResult(int req, int res, Intent data) {
        if (req == PICK && fileCb != null) {
            Uri[] r = null;
            if (res == RESULT_OK && data != null && data.getData() != null) r = new Uri[]{data.getData()};
            fileCb.onReceiveValue(r);
            fileCb = null;
        } else {
            super.onActivityResult(req, res, data);
        }
    }

    @Override
    public void onBackPressed() {
        if (web.getVisibility() == View.VISIBLE) showForm();
        else super.onBackPressed();
    }
}
