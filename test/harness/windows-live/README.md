# Harness Windows live preflight

Các file ở đây là fixture tổng hợp và bài kiểm script. Cách chạy trên máy có client nằm ở [docs/windows-live/README.md](../../../docs/windows-live/README.md).

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\test\harness\windows-live\run-tests.ps1
```

Bài này kiểm phân loại `blocked` / `skip`, fixture có đường dẫn dấu cách, timeout, mã thoát, và việc xóa thư mục tạm. `fixtures/sample-pass.jsonl` không phải ảnh client. Chuỗi `DoNotLogSecretName` cố ý nằm trong fixture để xác nhận log không chép trường lạ.
