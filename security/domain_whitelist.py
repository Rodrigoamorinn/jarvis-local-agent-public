"""
domain_whitelist.py — Regras de dominios para o Jarvis.

3 categorias:
  - SAFE: APIs publicas e portais oficiais conhecidos (amarelo)
  - RESTRICTED: tax sale / leilao / legal (vermelho — precisa confirmar)
  - BLOCKED: sites com ToS anti-scraping explicito ou risco legal (bloqueado)

Dominios nao listados retornam "unknown" e sao tratados como VERMELHO pelo
command_guard (confirma antes).

Edite este arquivo manualmente quando quiser liberar ou bloquear novos dominios.
"""

from __future__ import annotations
from typing import Literal

from .config import get as get_config

Status = Literal["safe", "restricted", "blocked", "unknown"]

# ---------- SAFE — APIs publicas, docs oficiais ----------
SAFE = {
    # Anthropic / dev tools
    "docs.anthropic.com",
    "docs.claude.com",
    "github.com",
    "raw.githubusercontent.com",
    "pypi.org",
    "pypi.python.org",
    "files.pythonhosted.org",
    # Gov / publico oficial
    "irs.gov",
    "treasury.gov",
    "census.gov",
    # Tempo / referencia basica
    "wikipedia.org",
    "en.wikipedia.org",
    "pt.wikipedia.org",
}

# ---------- RESTRICTED — tax sale e leilao (vermelho) ----------
# Esses sites sao exemplos onde o usuario pode precisar navegar, mas scraping automatizado
# pode tirar elegibilidade como bidder OU violar ToS. Ler manual / abrir navegador = OK
# com confirmacao. Playwright/Selenium = BLOCK via command_guard.
RESTRICTED = {
    # Illinois tax sale portals
    "sangamonil.gov",
    "co.sangamon.il.us",
    "cookcountytreasurer.com",
    "cookcountyil.gov",
    "cookcountyassessor.com",
    "dupageco.org",
    "lakecountyil.gov",
    "willcountyillinois.com",
    "mchenrycountyil.gov",
    "kanecountyil.gov",
    "madisoncountyil.gov",
    "stclaircountyil.gov",
    "peoriacounty.gov",
    "winnebagocountyil.gov",
    # Plataformas nacionais de tax sale / auction
    "bid4assets.com",
    "realauction.com",
    "govease.com",
    "zeusauction.com",
    "grantstreet.com",
    "tax-sale.info",
    "taxsaleresources.com",
    # Real estate data
    "realtor.com",
    "zillow.com",
    "redfin.com",
    "propertyshark.com",
    "attomdata.com",
    # Insurance / public reference
    "naic.org",
}

# ---------- BLOCKED — scraping nao permitido / risco legal ----------
BLOCKED = {
    # ToS anti-scraping explicitos
    "linkedin.com",
    "www.linkedin.com",
    "facebook.com",
    "www.facebook.com",
    # Financeiro — so acesso manual
    "chase.com",
    "bankofamerica.com",
    "wellsfargo.com",
    "fidelity.com",
    "schwab.com",
    "coinbase.com",
    "robinhood.com",
    # Paywall / copyright heavy
    "nytimes.com",
    "wsj.com",
    "ft.com",
    "bloomberg.com",
}


def lookup(hostname: str) -> Status:
    """Retorna o status do hostname. Matching exato ou por sufixo (subdominios)."""
    if not hostname:
        return "unknown"
    h = hostname.lower().strip()

    cfg = get_config()

    for pat in cfg.domains_deny:
        if _match_domain_pattern(h, pat):
            return "blocked"
    for pat in cfg.domains_allow:
        if _match_domain_pattern(h, pat):
            return "safe"

    for domain_set, status in [(BLOCKED, "blocked"), (RESTRICTED, "restricted"), (SAFE, "safe")]:
        if h in domain_set:
            return status  # type: ignore[return-value]
        for d in domain_set:
            if h.endswith("." + d):
                return status  # type: ignore[return-value]
    return "unknown"


def add_safe(domain: str) -> None:
    SAFE.add(domain.lower().strip())


def add_restricted(domain: str) -> None:
    RESTRICTED.add(domain.lower().strip())


def add_blocked(domain: str) -> None:
    BLOCKED.add(domain.lower().strip())


def _match_domain_pattern(hostname: str, pattern: str) -> bool:
    p = (pattern or "").strip().lower()
    if not p:
        return False
    if p.startswith("*."):
        suffix = p[2:]
        return hostname == suffix or hostname.endswith("." + suffix)
    return hostname == p or hostname.endswith("." + p)


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("uso: python domain_whitelist.py <hostname>")
        sys.exit(1)
    print(f"{sys.argv[1]} -> {lookup(sys.argv[1])}")
