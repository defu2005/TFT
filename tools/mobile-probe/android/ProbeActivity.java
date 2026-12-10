package dev.tftcoach.mobileprobe;

import android.app.Activity;
import android.content.Intent;
import android.media.projection.MediaProjectionConfig;
import android.media.projection.MediaProjectionManager;
import android.os.Bundle;
import android.widget.Button;

public final class ProbeActivity extends Activity {
    @Override
    protected void onCreate(Bundle savedState) {
        super.onCreate(savedState);
        Button start = new Button(this);
        start.setText("Bắt đầu đo luồng ảnh Android");
        start.setOnClickListener(v -> {
            MediaProjectionManager manager = getSystemService(MediaProjectionManager.class);
            startActivityForResult(manager.createScreenCaptureIntent(
                MediaProjectionConfig.createConfigForDefaultDisplay()), 1);
        });
        setContentView(start);
    }

    @Override
    protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request == 1 && result == RESULT_OK && data != null) {
            startForegroundService(new Intent(this, CaptureService.class)
                .putExtra("consent", data));
            finish();
        }
    }
}
