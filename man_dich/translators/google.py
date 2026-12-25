"""Google Translate không cần khoá. Đây là địa chỉ không chính thức."""
import requests

from .base import RateLimited, TranslateError, parse_retry_after


def writing_system(text: str) -> str:
    """Phân loại thô theo chữ viết: có kana là tiếng Nhật, chỉ chữ Hán là tiếng Trung."""
    han = False
    for ch in text:
        o = ord(ch)
        if 0x3041 <= o <= 0x30FF:
            return "kana"
        if 0xAC00 <= o <= 0xD7AF:
            return "hangul"
        han = han or 0x3400 <= o <= 0x9FFF
    return "han" if han else "other"


class GoogleTranslator:
    URL = "https://translate.googleapis.com/translate_a/single"

    def __init__(self, session=None, timeout: float = 8.0):
        self.session = session or requests.Session()
        self.timeout = timeout

    def translate(self, texts, target, context=()):
        texts = [" ".join(t.split()) for t in texts]
        # Google đoán một ngôn ngữ nguồn cho cả yêu cầu. Gộp nhiều thứ tiếng
        # vào một lần gửi làm bản dịch sai, nên mỗi loại chữ gửi riêng.
        groups: dict[str, list[int]] = {}
        for i, t in enumerate(texts):
            groups.setdefault(writing_system(t), []).append(i)
        out = [""] * len(texts)
        for indexes in groups.values():
            for i, result in zip(indexes, self._batch([texts[i] for i in indexes], target), strict=True):
                out[i] = result
        return out

    def _batch(self, texts, target):
        if len(texts) > 1:
            parts = [p.strip() for p in self._request("\n".join(texts), target).split("\n")]
            if len(parts) == len(texts) and all(parts):
                # Câu cùng loại chữ nhưng khác tiếng có thể bị trả về nguyên
                # văn. Dịch riêng những câu đó.
                return [
                    self._request(t, target).strip() if p == t and any(c.isalpha() for c in t) else p
                    for t, p in zip(texts, parts)
                ]
        # Google gộp hoặc bỏ dòng: dịch lại từng câu để không lệch vị trí.
        return [self._request(t, target).strip() for t in texts]

    def _request(self, text, target):
        try:
            # Gửi văn bản trong thân yêu cầu, không đặt trong URL.
            resp = self.session.post(
                self.URL,
                params={"client": "gtx", "sl": "auto", "tl": target, "dt": "t"},
                data={"q": text},
                timeout=self.timeout,
            )
        except requests.RequestException as e:
            raise TranslateError("Không kết nối được Google Translate. Kiểm tra mạng.") from e
        if resp.status_code == 429:
            raise RateLimited("Google Translate đang giới hạn lượt dịch.",
                              parse_retry_after(resp.headers.get("Retry-After")))
        if resp.status_code != 200:
            raise TranslateError(f"Google Translate báo lỗi {resp.status_code}.")
        try:
            result = "".join(seg[0] for seg in resp.json()[0] if seg and seg[0])
        except (ValueError, TypeError, IndexError, KeyError) as e:
            raise TranslateError("Google Translate trả về dữ liệu lạ.") from e
        if not result.strip():
            raise TranslateError("Google Translate trả về kết quả rỗng.")
        return result
