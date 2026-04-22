"""
Driver de navegador baseado em Playwright.

Visao geral:
- Abre Chromium em modo VISIVEL por padrao (nao-headless) para voce ver o que acontece.
- Toda acao destrutiva (click em submit, upload, etc.) passa pelo ConfirmGate antes.
- O script pode extrair dados com .extract e armazenar no contexto da skill.
- profile_dir: se informado, usa launch_persistent_context -> cookies/storage
  sao preservados entre runs (essencial pra SSO Google/GitHub/etc).

Requer:
    pip install playwright
    playwright install chromium
"""
from __future__ import annotations
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, Optional


class BrowserDriver:
    def __init__(self, headless: bool = False, timeout_ms: int = 15000,
                 profile_dir: Optional[str] = None):
        self.headless = headless
        self.timeout_ms = timeout_ms
        self.profile_dir = profile_dir
        self._pw = None
        self._browser = None
        self._context = None
        self._page = None

    def _activate_browser_window(self) -> None:
        """Traz o navegador para frente no desktop do macOS quando possivel."""
        if self._page is None:
            return
        try:
            self._page.bring_to_front()
        except Exception:
            pass

        app_candidates = [
            "Chromium",
            "Google Chrome",
            "Google Chrome for Testing",
            "Chrome",
        ]
        for app_name in app_candidates:
            try:
                subprocess.run(
                    ["osascript", "-e", f'tell application "{app_name}" to activate'],
                    check=False,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=2,
                )
                break
            except Exception:
                continue

    # ----- lifecycle -----
    def iniciar(self) -> None:
        if self._page is not None:
            return
        try:
            from playwright.sync_api import sync_playwright  # type: ignore
        except ImportError as e:
            raise RuntimeError(
                "Playwright nao instalado. Rode: ~/Jarvis/instalar_skills.sh"
            ) from e

        self._pw = sync_playwright().start()

        if self.profile_dir:
            # Contexto persistente: cookies/localStorage persistem no profile_dir.
            # Primeira rodada: usuario loga manualmente no Google.
            # Runs subsequentes: cookies valem -> login automatico.
            profile = Path(self.profile_dir).expanduser()
            profile.mkdir(parents=True, exist_ok=True)

            # --- limpa locks orfaos (causa comum de "looping" / janela nova
            # sem sessao quando o Chromium anterior nao fechou limpo) ---
            for lock_name in ("SingletonLock", "SingletonCookie", "SingletonSocket"):
                lock = profile / lock_name
                try:
                    if lock.exists() or lock.is_symlink():
                        lock.unlink()
                except Exception:
                    pass

            self._context = self._pw.chromium.launch_persistent_context(
                user_data_dir=str(profile),
                headless=self.headless,
                args=[
                    "--no-first-run",
                    "--no-default-browser-check",
                    "--disable-blink-features=AutomationControlled",
                ],
            )
            # persistent_context nao tem self._browser separado
            paginas = self._context.pages
            self._page = paginas[0] if paginas else self._context.new_page()
        else:
            self._browser = self._pw.chromium.launch(headless=self.headless)
            self._context = self._browser.new_context()
            self._page = self._context.new_page()

        self._page.set_default_timeout(self.timeout_ms)
        if not self.headless:
            self._activate_browser_window()

    def fechar(self) -> None:
        try:
            if self._page:
                self._page.close()
        except Exception:
            pass
        try:
            if self._context:
                self._context.close()
        except Exception:
            pass
        try:
            if self._browser:
                self._browser.close()
        except Exception:
            pass
        try:
            if self._pw:
                self._pw.stop()
        except Exception:
            pass
        self._pw = self._browser = self._context = self._page = None

    # ----- acoes -----
    def open(self, url: str) -> str:
        self.iniciar()
        self._page.goto(url, wait_until="domcontentloaded")
        if not self.headless:
            self._activate_browser_window()
        return f"Abri {url}"

    def fill(self, selector: str, value: str) -> str:
        self._page.fill(selector, value)
        # mascarar senhas no log
        shown = ("*" * min(len(value), 8)) if "pass" in selector.lower() else value
        return f"Preencheu {selector} com {shown!r}"

    def click(self, selector: str) -> str:
        self._page.click(selector)
        if not self.headless:
            self._activate_browser_window()
        return f"Clicou em {selector}"

    def press(self, key: str) -> str:
        self._page.keyboard.press(key)
        if not self.headless:
            self._activate_browser_window()
        return f"Pressionou {key}"

    def wait_for(self, selector: str, timeout_ms: Optional[int] = None) -> str:
        self._page.wait_for_selector(selector, timeout=timeout_ms or self.timeout_ms)
        if not self.headless:
            self._activate_browser_window()
        return f"Esperou por {selector}"

    def extract(self, selector: str, attr: Optional[str] = None) -> str:
        el = self._page.locator(selector).first
        if attr:
            return el.get_attribute(attr) or ""
        return (el.inner_text() or "").strip()

    def screenshot(self, path: str) -> str:
        self._page.screenshot(path=path, full_page=True)
        return f"Screenshot salvo em {path}"

    def snapshot_temp(self, prefix: str = "jarvis-browser") -> str:
        temp_dir = Path(tempfile.gettempdir()) / "jarvis-monitor"
        temp_dir.mkdir(parents=True, exist_ok=True)
        path = temp_dir / f"{prefix}.png"
        self._page.screenshot(path=str(path), full_page=False)
        return str(path)

    def url_atual(self) -> str:
        return self._page.url if self._page else ""

    def show_on_desktop(self) -> None:
        if not self.headless:
            self._activate_browser_window()

    # ----- info -----
    def info(self) -> Dict[str, Any]:
        return {
            "ativo": self._page is not None,
            "url": self.url_atual(),
            "headless": self.headless,
        }
