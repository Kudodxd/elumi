"""DeepL qua API chính thức, cần khoá của người dùng.

Theo tài liệu DeepL (tháng 12/2026): khoá gói Free kết thúc bằng ":fx" và dùng
máy chủ riêng, các khoá còn lại dùng máy chủ chính. Nếu DeepL đổi quy ước, app
thử máy chủ còn lại một lần khi khoá bị từ chối.
"""
import requests

from .base import RateLimited, TranslateError, parse_retry_after

MAIN, FREE = "https://api.deepl.com", "https://api-free.deepl.com"
# Mã của app -> các mã DeepL chấp nhận được, ưu tiên từ trái sang.
CODES = {"zh-CN": ("zh-hans", "zh"), "zh-TW": ("zh-hant",), "en": ("en-us", "en"),
         "fr": ("fr", "fr-fr"), "de": ("de", "de-de"), "es": ("es", "es-es")}


class DeepLTranslator:
    def __init__(self, api_key: str | None, session=None, timeout: float = 10.0):
        if not api_key:
            raise TranslateError("Chưa có khoá DeepL. Nhập khoá trong cửa sổ Màn Dịch.")
        self._headers = {"Authorization": f"DeepL-Auth-Key {api_key}"}
        self.hosts = [FREE, MAIN] if api_key.endswith(":fx") else [MAIN, FREE]
        self.session = session or requests.Session()
        self.timeout = timeout
        self._targets: set[str] | None = None

    def translate(self, texts, target, context=()):
        body = {"text": list(texts), "target_lang": self.target_code(target).upper()}
        if context:
            body["context"] = "\n".join(context)  # DeepL không tính tiền phần này
        data = self._call("POST", "/v2/translate", json=body)
        try:
            result = [t["text"].strip() for t in data["translations"]]
        except (KeyError, TypeError, AttributeError) as e:
            raise TranslateError("DeepL trả về dữ liệu lạ.") from e
        if len(result) != len(body["text"]):
            raise TranslateError("DeepL trả về số câu không khớp.")
        return result

    def target_code(self, target: str) -> str:
        """Hỏi DeepL danh sách ngôn ngữ đích một lần rồi chọn mã phù hợp."""
        if self._targets is None:
            data = self._call("GET", "/v3/languages", params={"resource": "translate_text"})
            try:
                self._targets = {x["lang"].lower() for x in data if x["usable_as_target"]}
            except (KeyError, TypeError, AttributeError) as e:
                raise TranslateError("DeepL trả về dữ liệu lạ.") from e
        for code in CODES.get(target, (target.lower(),)):
            if code in self._targets:
                return code
        raise TranslateError("DeepL chưa hỗ trợ dịch sang ngôn ngữ này.")

    def _call(self, method: str, path: str, **kwargs):
        resp = self._send(method, self.hosts[0], path, **kwargs)
        if resp.status_code == 403 and len(self.hosts) > 1:
            other = self._send(method, self.hosts[1], path, **kwargs)
            if other.status_code != 403:
                self.hosts, resp = [self.hosts[1]], other
        status = resp.status_code
        if status == 200:
            self.hosts = self.hosts[:1]
            try:
                return resp.json()
            except ValueError as e:
                raise TranslateError("DeepL trả về dữ liệu lạ.") from e
        if status in (429, 529):
            raise RateLimited("DeepL đang giới hạn lượt gọi.", parse_retry_after(resp.headers.get("Retry-After")))
        if status == 403:
            raise TranslateError("DeepL từ chối khoá này. Kiểm tra lại khoá API.")
        if status == 456:
            raise TranslateError("Đã dùng hết số ký tự của gói DeepL.")
        raise TranslateError(f"DeepL báo lỗi {status}.")

    def _send(self, method, host, path, **kwargs):
        try:
            return self.session.request(method, host + path, headers=self._headers, timeout=self.timeout, **kwargs)
        except requests.RequestException:
            # Không đính kèm lỗi gốc: nó có thể chứa phần đầu yêu cầu, tức là cả khoá.
            raise TranslateError("Không kết nối được DeepL. Kiểm tra mạng.") from None
