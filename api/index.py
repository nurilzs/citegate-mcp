import sys
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from citegate.http_server import Handler


class handler(Handler):
    def _restore_rewritten_path(self) -> None:
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query, keep_blank_values=True)
        if "__path" in query:
            target = query.pop("__path")[0]
            rest = urlencode(query, doseq=True)
            self.path = f"{target}?{rest}" if rest else target

    def do_GET(self) -> None:
        self._restore_rewritten_path()
        super().do_GET()

    def do_POST(self) -> None:
        self._restore_rewritten_path()
        super().do_POST()