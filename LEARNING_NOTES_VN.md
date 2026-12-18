# DocuExtract AI — Ghi Chú Kiến Trúc & Luyện Phỏng Vấn Khách Hàng Upwork

Tài liệu này giải thích các quyết định thiết kế kỹ thuật cốt lõi trong dự án **DocuExtract AI** để bạn có thể tự tin trình bày, bảo vệ kiến trúc và trả lời câu hỏi kỹ thuật khi gọi video (discovery call) với khách hàng trên Upwork.

---

## 1. Luồng Xử Lý Dữ Liệu Tổng Thể (Architecture Walkthrough)

1. **FastAPI `UploadFile` & Kiểm Tra Đầu Vào (`app/main.py`, `app/extractor.py`)**:
   - Endpoint `POST /api/extract` nhận danh sách file qua `list[UploadFile] = File(...)` (multipart form-data).
   - Thay vì tin tưởng `content_type` từ trình duyệt (rất dễ bị giả mạo), hệ thống kiểm tra **đuôi file hợp lệ** (`{".pdf", ".txt"}`), **file rỗng 0-byte**, và **giới hạn 10 MB** (`MAX_FILE_SIZE_BYTES`) trước khi đưa vào parser. Nếu vi phạm, API trả về HTTP `400` với thông báo rõ ràng thay vì crash 500.

2. **Trích Xuất Văn Bản PDF với `pypdf`**:
   - Dùng `PdfReader(io.BytesIO(file_bytes))` để đọc trực tiếp từ bộ nhớ (in-memory), không ghi file rác xuống ổ cứng server.
   - Bắt ngoại lệ `PdfReadError` để phát hiện file PDF hỏng (corrupted) và kiểm tra text trống (để phân biệt PDF dạng ảnh scan cần OCR).

3. **Kiến Trúc Lai (Deterministic-First + Optional Gemini 2.5 Flash Fallback)**:
   - **Deterministic Hybrid Parser (`parse_invoice_deterministic`)**: Dùng regex có cấu trúc để trích xuất Vendor, Customer, Invoice Number, chuẩn hóa ngày về `YYYY-MM-DD`, nhận diện tiền tệ (`USD`, `EUR`, `GBP`, `VND`), và tách từng dòng hàng (`LineItem`). Chạy tức thì, tốn `$0` API cost, hoạt động tốt ngay cả khi mất mạng hoặc hết quota.
   - **Gemini 2.5 Flash (Optional)**: Khi bật `prefer_llm=True` và có `GEMINI_API_KEY`, hệ thống gọi REST API với `responseMimeType: "application/json"` và `responseSchema` chặt chẽ. Quan trọng: mọi lỗi mạng/503/JSON sai cấu trúc đều tự động **graceful fallback** về `deterministic-hybrid` nên người dùng không bao giờ bị lỗi HTTP 500.

4. **Pydantic v2 Data Contracts & Automated Arithmetic Audit (`app/models.py`, `app/extractor.py`)**:
   - Mọi bản ghi đều được ép kiểu và kiểm định bằng Pydantic v2 (`InvoiceRecord`, `LineItem`, `AuditReport`).
   - **Nguyên tắc vàng cho AI trong kế toán**: Không bao giờ để LLM "tự sửa số cho khớp". Hệ thống yêu cầu trích xuất đúng con số in trên hóa đơn, sau đó **code Python thuần** thực hiện phép kiểm toán:
     - `abs(sum(line_items) - subtotal) <= 0.02`
     - `abs((subtotal + tax) - total) <= 0.02`
     - `delta = round(total - (subtotal + tax), 2)`
   - Ví dụ với file mẫu `apex_supply_discrepancy.pdf`, hóa đơn bị tính dư **+45.00 USD** — hệ thống lập tức gắn cờ `DISCREPANCY` và ghi rõ cảnh báo cho kế toán viên kiểm tra trước khi thanh toán.

5. **Bảo Mật Xuất Excel/CSV Chống Formula Injection (`app/exporter.py`)**:
   - **Lỗ hổng CSV / Excel Formula Injection (DDE Attack)**: Nếu một nhà cung cấp ác ý đặt tên công ty hoặc mô tả mặt hàng là `=CMD|' /C calc'!A0` hoặc `=HYPERLINK(...)`, khi kế toán viên mở file CSV/XLSX bằng Microsoft Excel, Excel có thể thực thi công thức độc hại.
   - **Giải pháp (`sanitize_cell`)**: Mọi giá trị chuỗi (`str`) bắt đầu bằng `=`, `+`, `-`, `@` (kể cả có khoảng trắng phía trước) đều được thêm dấu nháy đơn `'` ở đầu (ví dụ `'=CMD|...`), buộc Excel hiển thị như văn bản thuần. Các cột số (`float`) giữ nguyên kiểu số để kế toán vẫn dùng được hàm `SUM()` bình thường.
   - Workbook `.xlsx` gồm 2 sheet chuyên nghiệp: `Invoices_Summary` (tổng hợp + cột `VERIFIED`/`DISCREPANCY`) và `Line_Items` (chi tiết từng dòng hàng để đối soát ERP/QuickBooks/Xero).

---

## 2. 5 Câu Hỏi Thường Gặp Từ Khách Hàng Upwork & Cách Trả Lời

### Câu 1: "Nếu hóa đơn của tôi là bản scan ảnh mờ hoặc PDF từ nhiều nhà cung cấp có bố cục khác nhau thì sao?"
> **Cách trả lời:** "Kiến trúc tôi thiết kế theo mô hình **Hybrid Pipeline**: với PDF dạng text chuẩn, parser deterministic xử lý cực nhanh và miễn phí. Khi gặp hóa đơn layout phức tạp từ hàng trăm nhà cung cấp khác nhau, hệ thống chuyển sang **Gemini 2.5 Flash với Structured JSON Schema** (và có thể mở rộng truyền thẳng file PDF/ảnh vào multimodal input của Gemini hoặc kết hợp OCR như Google Document AI / AWS Textract). Quan trọng nhất là tầng **Arithmetic Audit** bằng Python luôn chạy sau cùng để đảm bảo AI không bao giờ ảo giác số tiền."

### Câu 2: "Làm sao tôi tin được AI không bịa số liệu kế toán (hallucination)?"
> **Cách trả lời:** "Đó là lý do tôi xây dựng lớp **Deterministic Arithmetic Audit** độc lập với AI. Thay vì tin kết quả trích xuất một cách mù quáng, hệ thống tự cộng lại toàn bộ từng dòng hàng (`qty * unit_price`), đối chiếu với `Subtotal`, cộng `Tax/VAT` và so với `Total` in trên hóa đơn trong biên sai số `±0.02`. Bất kỳ chênh lệch nào — dù do AI đọc nhầm hay do chính nhà cung cấp tính sai hóa đơn — đều bị gắn cờ màu vàng `DISCREPANCY` kèm giá trị `delta` để kế toán kiểm tra trước khi nhập sổ."

### Câu 3: "Hệ thống có thể kết nối trực tiếp vào QuickBooks, Xero, NetSuite hoặc Google Sheets không?"
> **Cách trả lời:** "Hoàn toàn được. Hiện tại backend đã tách biệt hoàn toàn lớp trích xuất (trả về JSON chuẩn hóa theo Pydantic v2 schema) và lớp xuất dữ liệu (`app/exporter.py`). Để tích hợp ERP, chúng ta chỉ cần thêm một adapter gọi REST API của QuickBooks Online, Xero hoặc đẩy thẳng vào Google Sheets / PostgreSQL mà không cần sửa logic trích xuất cốt lõi."

### Câu 4: "Chi phí vận hành (API cost) nếu công ty tôi xử lý 5.000 hóa đơn mỗi tháng là bao nhiêu?"
> **Cách trả lời:** "Với kiến trúc lai này, các hóa đơn định kỳ từ những nhà cung cấp quen thuộc có thể đi qua nhánh deterministic với **chi phí API bằng 0**. Với các hóa đơn mới cần dùng Gemini 2.5 Flash, chi phí ước tính chỉ khoảng vài USD cho 5.000 hóa đơn, và có thể triển khai container Docker gọn nhẹ trên Render, Railway hoặc AWS ECS với chi phí hạ tầng dưới $20/tháng."

### Câu 5: "Bạn xử lý vấn đề bảo mật dữ liệu tài chính và file upload như thế nào?"
> **Cách trả lời:** "Tôi áp dụng 3 lớp bảo vệ ngay từ đầu: (1) Kiểm tra chặt đuôi file, chặn file 0-byte, file PDF lỗi và giới hạn kích thước 10 MB; (2) Xử lý file hoàn toàn trong RAM (`BytesIO`), không lưu trữ hóa đơn nhạy cảm xuống đĩa nếu không yêu cầu; (3) Áp dụng **OWASP CSV/Excel Formula-Injection Sanitization** cho mọi ô văn bản xuất ra để bảo vệ máy tính của đội ngũ kế toán khi mở file `.xlsx` và `.csv`."
