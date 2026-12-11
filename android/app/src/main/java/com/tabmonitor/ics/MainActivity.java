package com.tabmonitor.ics;

import android.app.Activity;
import android.content.SharedPreferences;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.MotionEvent;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.Toast;

import java.io.BufferedOutputStream;
import java.io.DataInputStream;
import java.io.IOException;
import java.io.OutputStreamWriter;
import java.io.PrintWriter;
import java.net.InetSocketAddress;
import java.net.Socket;

public class MainActivity extends Activity {

    private static final int VIDEO_PORT = 5005;
    private static final int TOUCH_PORT = 5006;
    private static final String PREFS_NAME = "TabMonitorPrefs";
    private static final String KEY_IP = "last_ip";

    private ImageView screenView;
    private LinearLayout controlBar;
    private EditText ipInput;
    private Button connectBtn, hideBarBtn, showBarBtn;

    private Handler uiHandler = new Handler(Looper.getMainLooper());
    private volatile boolean running = false;

    private Socket videoSocket;
    private Socket touchSocket;
    private PrintWriter touchWriter;

    private long downTime = 0;
    private float downX = 0f, downY = 0f;
    private boolean movedSignificantly = false;
    private boolean twoFingerScroll = false;
    private float lastScrollY = 0f;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setContentView(R.layout.activity_main);

        screenView = (ImageView) findViewById(R.id.screenView);
        controlBar = (LinearLayout) findViewById(R.id.controlBar);
        ipInput = (EditText) findViewById(R.id.ipInput);
        connectBtn = (Button) findViewById(R.id.connectBtn);
        hideBarBtn = (Button) findViewById(R.id.hideBarBtn);
        showBarBtn = (Button) findViewById(R.id.showBarBtn);

        SharedPreferences prefs = getSharedPreferences(PREFS_NAME, MODE_PRIVATE);
        ipInput.setText(prefs.getString(KEY_IP, "192.168.1."));

        connectBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                if (!running) {
                    String ip = ipInput.getText().toString().trim();
                    if (ip.isEmpty()) {
                        Toast.makeText(MainActivity.this, "Masukkan IP PC dulu", Toast.LENGTH_SHORT).show();
                        return;
                    }
                    getSharedPreferences(PREFS_NAME, MODE_PRIVATE).edit().putString(KEY_IP, ip).apply();
                    startConnection(ip);
                } else {
                    stopConnection();
                }
            }
        });

        hideBarBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                controlBar.setVisibility(View.GONE);
                showBarBtn.setVisibility(View.VISIBLE);
            }
        });

        showBarBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                controlBar.setVisibility(View.VISIBLE);
                showBarBtn.setVisibility(View.GONE);
            }
        });

        screenView.setOnTouchListener(new View.OnTouchListener() {
            @Override
            public boolean onTouch(View v, MotionEvent event) {
                if (!running || screenView.getWidth() <= 0 || screenView.getHeight() <= 0) {
                    return false;
                }

                int pointerCount = event.getPointerCount();
                int actionMasked = event.getActionMasked();

                float normX = Math.max(0f, Math.min(1f, event.getX(0) / (float) screenView.getWidth()));
                float normY = Math.max(0f, Math.min(1f, event.getY(0) / (float) screenView.getHeight()));

                if (pointerCount >= 2) {
                    if (!twoFingerScroll) {
                        twoFingerScroll = true;
                        lastScrollY = event.getY(0);
                    } else {
                        float dy = lastScrollY - event.getY(0);
                        lastScrollY = event.getY(0);
                        int scrollUnits = (int) (dy / 12f);
                        if (scrollUnits != 0) {
                            sendTouchCmd("SCROLL:" + scrollUnits);
                        }
                    }
                    return true;
                }

                if (actionMasked == MotionEvent.ACTION_DOWN) {
                    twoFingerScroll = false;
                    movedSignificantly = false;
                    downTime = System.currentTimeMillis();
                    downX = event.getX(0);
                    downY = event.getY(0);
                    sendTouchCmd("DOWN:" + normX + ":" + normY);
                    return true;
                } else if (actionMasked == MotionEvent.ACTION_MOVE) {
                    if (twoFingerScroll) {
                        twoFingerScroll = false;
                        lastScrollY = event.getY(0);
                        return true;
                    }
                    float dist = Math.abs(event.getX(0) - downX) + Math.abs(event.getY(0) - downY);
                    if (dist > 14f) {
                        movedSignificantly = true;
                    }
                    sendTouchCmd("MOVE:" + normX + ":" + normY);
                    return true;
                } else if (actionMasked == MotionEvent.ACTION_UP || actionMasked == MotionEvent.ACTION_CANCEL) {
                    long heldMs = System.currentTimeMillis() - downTime;
                    sendTouchCmd("UP:" + normX + ":" + normY);
                    if (!movedSignificantly && heldMs >= 550) {
                        sendTouchCmd("RCLICK:" + normX + ":" + normY);
                    }
                    twoFingerScroll = false;
                    return true;
                }

                return true;
            }
        });
    }

    private void startConnection(final String ip) {
        running = true;
        connectBtn.setText("Putus");

        new Thread(new Runnable() {
            @Override
            public void run() {
                try {
                    videoSocket = new Socket();
                    videoSocket.setTcpNoDelay(true);
                    videoSocket.connect(new InetSocketAddress(ip, VIDEO_PORT), 4000);

                    touchSocket = new Socket();
                    touchSocket.setTcpNoDelay(true);
                    touchSocket.connect(new InetSocketAddress(ip, TOUCH_PORT), 4000);

                    touchWriter = new PrintWriter(
                            new OutputStreamWriter(new BufferedOutputStream(touchSocket.getOutputStream()), "UTF-8"),
                            true
                    );

                    uiHandler.post(new Runnable() {
                        @Override
                        public void run() {
                            Toast.makeText(MainActivity.this, "Terhubung ke " + ip, Toast.LENGTH_SHORT).show();
                            controlBar.setVisibility(View.GONE);
                            showBarBtn.setVisibility(View.VISIBLE);
                        }
                    });

                    DataInputStream in = new DataInputStream(videoSocket.getInputStream());
                    while (running) {
                        int frameLen = in.readInt();
                        if (frameLen <= 0 || frameLen > 5 * 1024 * 1024) {
                            break;
                        }
                        byte[] jpgBytes = new byte[frameLen];
                        in.readFully(jpgBytes);

                        BitmapFactory.Options opts = new BitmapFactory.Options();
                        opts.inPreferredConfig = Bitmap.Config.RGB_565;
                        final Bitmap bmp = BitmapFactory.decodeByteArray(jpgBytes, 0, jpgBytes.length, opts);

                        if (bmp != null) {
                            uiHandler.post(new Runnable() {
                                @Override
                                public void run() {
                                    if (running) {
                                        screenView.setImageBitmap(bmp);
                                    }
                                }
                            });
                        }
                    }
                } catch (final Exception e) {
                    uiHandler.post(new Runnable() {
                        @Override
                        public void run() {
                            if (running) {
                                Toast.makeText(MainActivity.this, "Koneksi gagal/terputus", Toast.LENGTH_SHORT).show();
                            }
                        }
                    });
                } finally {
                    stopConnection();
                }
            }
        }).start();
    }

    private void sendTouchCmd(final String cmd) {
        if (!running || touchWriter == null) return;
        new Thread(new Runnable() {
            @Override
            public void run() {
                try {
                    if (touchWriter != null) {
                        touchWriter.println(cmd);
                    }
                } catch (Exception ignored) {
                }
            }
        }).start();
    }

    private void stopConnection() {
        running = false;
        try {
            if (videoSocket != null) videoSocket.close();
        } catch (IOException ignored) {
        }
        try {
            if (touchSocket != null) touchSocket.close();
        } catch (IOException ignored) {
        }
        videoSocket = null;
        touchSocket = null;
        touchWriter = null;

        uiHandler.post(new Runnable() {
            @Override
            public void run() {
                connectBtn.setText("Hubungkan");
                controlBar.setVisibility(View.VISIBLE);
                showBarBtn.setVisibility(View.GONE);
            }
        });
    }

    @Override
    protected void onDestroy() {
        stopConnection();
        super.onDestroy();
    }
}
