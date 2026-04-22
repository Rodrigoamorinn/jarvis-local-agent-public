"""
Wrapper do macOS Keychain.

Armazena credenciais como generic-password por servico:
    security add-generic-password -s jarvis-skills -a <nome> -w <valor>

Uso no runner:
    from .keychain import get_segredo
    senha = get_segredo("banco_itau_senha")
"""
from __future__ import annotations
import subprocess


SERVICE_PREFIX = "jarvis-skills"


def get_segredo(nome: str, service: str = SERVICE_PREFIX) -> str:
    """
    Retorna o valor do Keychain para <service>/<nome>.
    Se nao existir, levanta KeyError.
    """
    try:
        out = subprocess.run(
            ["security", "find-generic-password", "-s", service, "-a", nome, "-w"],
            check=True, capture_output=True, text=True
        ).stdout.strip()
        return out
    except subprocess.CalledProcessError as e:
        raise KeyError(f"Nenhum segredo '{nome}' em {service} (codigo {e.returncode}).")


def set_segredo(nome: str, valor: str, service: str = SERVICE_PREFIX) -> None:
    """
    Cria/atualiza valor no Keychain. Pede aprovacao do usuario no primeiro uso.
    """
    # -U = update if exists
    subprocess.run(
        ["security", "add-generic-password", "-s", service, "-a", nome, "-w", valor, "-U"],
        check=True
    )


def existe(nome: str, service: str = SERVICE_PREFIX) -> bool:
    try:
        subprocess.run(
            ["security", "find-generic-password", "-s", service, "-a", nome],
            check=True, capture_output=True
        )
        return True
    except subprocess.CalledProcessError:
        return False


def remover(nome: str, service: str = SERVICE_PREFIX) -> bool:
    try:
        subprocess.run(
            ["security", "delete-generic-password", "-s", service, "-a", nome],
            check=True, capture_output=True
        )
        return True
    except subprocess.CalledProcessError:
        return False
