package dev.tftcoach.mobileprobe;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.Service;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.graphics.PixelFormat;
import android.hardware.display.DisplayManager;
import android.hardware.display.VirtualDisplay;
import android.media.Image;
import android.media.ImageReader;
import android.media.projection.MediaProjection;
import android.media.projection.MediaProjectionManager;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.IBinder;
import android.os.SystemClock;
import android.util.Log;
import android.view.Display;
import android.graphics.Point;

public final class CaptureService extends Service {
    private static final String TAG = "TftMobileProbe";
    private HandlerThread thread;
    private ImageReader reader;
    private MediaProjection projection;
    private VirtualDisplay display;
    private int frames;
    private long firstNs;
    private long lastNs;

    @Override
    public int onStartCommand(Intent intent, int flags, int id) {
        if (intent == null || projection != null) return START_NOT_STICKY;
        NotificationManager manager = getSystemService(NotificationManager.class);
        manager.createNotificationChannel(new NotificationChannel(
            "capture", "TFT capture probe", NotificationManager.IMPORTANCE_LOW));
        Notification notice = new Notification.Builder(this, "capture")
            .setSmallIcon(android.R.drawable.ic_menu_camera)
            .setContentTitle("Đo luồng ảnh TFT trong 25 giây")
            .build();
        startForeground(1, notice, ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION);
        try {
            Intent consent = intent.getParcelableExtra("consent", Intent.class);
            projection = getSystemService(MediaProjectionManager.class)
                .getMediaProjection(RESULT_OK, consent);
            thread = new HandlerThread("tft-capture");
            thread.start();
            Handler worker = new Handler(thread.getLooper());
            projection.registerCallback(new MediaProjection.Callback() {
                @Override public void onStop() { stopSelf(); }
                @Override public void onCapturedContentResize(int width, int height) {
                    Log.i(TAG, "Content size " + width + "x" + height);
                }
            }, worker);
            Display physical = getSystemService(DisplayManager.class).getDisplay(Display.DEFAULT_DISPLAY);
            Point size = new Point();
            physical.getRealSize(size);
            reader = ImageReader.newInstance(size.x, size.y, PixelFormat.RGBA_8888, 3);
            reader.setOnImageAvailableListener(this::read, worker);
            display = projection.createVirtualDisplay("tft-probe", size.x, size.y,
                getResources().getDisplayMetrics().densityDpi, DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR,
                reader.getSurface(), null, worker);
            worker.postDelayed(this::stopSelf, 25_000);
            Log.i(TAG, "Capture started on device at " + size.x + "x" + size.y);
        } catch (RuntimeException e) {
            Log.e(TAG, "Capture setup failed", e);
            stopSelf();
        }
        return START_NOT_STICKY;
    }

    private void read(ImageReader source) {
        try (Image image = source.acquireLatestImage()) {
            if (image == null) return;
            long now = SystemClock.elapsedRealtimeNanos();
            if (frames++ == 0) firstNs = now;
            if (frames == 1 || frames % 15 == 0) {
                Image.Plane plane = image.getPlanes()[0];
                int center = (image.getHeight() / 2) * plane.getRowStride()
                    + (image.getWidth() / 2) * plane.getPixelStride();
                int pixel = plane.getBuffer().get(center) & 255;
                double hz = frames == 1 ? 0 : (frames - 1) * 1e9 / (now - firstNs);
                Log.i(TAG, "frame=" + frames + " meanFps=" + hz
                    + " gapMs=" + (lastNs == 0 ? 0 : (now - lastNs) / 1e6)
                    + " centerRed=" + pixel);
            }
            lastNs = now;
        }
    }

    @Override public IBinder onBind(Intent intent) { return null; }

    @Override public void onDestroy() {
        if (display != null) display.release();
        if (thread != null) {
            Handler worker = new Handler(thread.getLooper());
            worker.post(() -> {
                if (reader != null) reader.close();
                if (projection != null) projection.stop();
                Log.i(TAG, "Capture stopped. Frames=" + frames);
                thread.quitSafely();
            });
        }
        super.onDestroy();
    }
    private static final int RESULT_OK = android.app.Activity.RESULT_OK;
}
