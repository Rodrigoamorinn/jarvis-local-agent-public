# Jarvis GitHub Release Guide

Este guia prepara o Jarvis para ser publicado no GitHub sem enviar dados locais,
cache pesado, perfis de navegador, logs ou artefatos privados.

## 1. O que nao deve subir

Estes itens ficam fora do GitHub pelo `.gitignore`:

- `venv/`
- `cache/`
- `logs/`
- `browser-profiles/`
- `whisper.cpp/`
- `whisper-models/`
- `.backup*/`
- `workspace/research/`
- `workspace/tasks/`
- `workspace/counties/`
- `workspace/reports/`
- `orb_position.json`
- `runtime_mode.txt`
- `tts_engine.txt`

## 2. Checagem antes do primeiro commit

Rode:

```bash
cd ~/Jarvis
git status --short
git check-ignore -v venv cache logs browser-profiles runtime_mode.txt
```

Se algum arquivo privado aparecer em `git status`, adicione ao `.gitignore`
antes de commitar.

## 3. Criar o repositorio local

```bash
cd ~/Jarvis
git init
git add .
git status --short
git commit -m "Initial Jarvis local agent workspace"
```

## 4. Criar o repositorio no GitHub

Pelo navegador:

1. Acesse `https://github.com/new`.
2. Nome sugerido: `jarvis-local-agent`.
3. Escolha `Private` enquanto o projeto ainda estiver em revisao.
4. Nao marque README, `.gitignore` ou license no GitHub, porque o projeto ja tem arquivos locais.

Depois conecte:

```bash
git branch -M main
git remote add origin https://github.com/SEU_USUARIO/jarvis-local-agent.git
git push -u origin main
```

## 5. Recomendacao

Comece como repositorio privado. Depois que remover nomes pessoais, rotas locais,
configuracoes de voz, screenshots e qualquer detalhe privado, voce pode
transformar em publico.
