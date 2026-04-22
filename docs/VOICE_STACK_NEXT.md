# Voice Stack Next

Objetivo: deixar o Jarvis mais humano sem pagar o custo alto do XTTS em toda interacao.

## Perfis recomendados

`XTTS neural`
- melhor naturalidade atual
- pior latencia
- ideal para demos, leituras maiores e conversas mais importantes

`macOS say premium`
- muito mais rapido
- menos natural que XTTS, mas bem melhor que o `say` comum
- ideal para uso diario quando resposta rapida importa mais

`Piper local`
- leve e previsivel
- mais rapido que XTTS
- normalmente menos natural que XTTS, mas melhor controle local

## Ordem sugerida de testes

1. Testar `XTTS` ja otimizado e sem fillers.
2. Testar uma voz `say premium` como fallback principal de uso diario.
3. Testar `Piper` como alternativa local estavel.

## Comando de diagnostico

```bash
bash ~/Jarvis/scripts/voice_probe.sh
```

## Direcao recomendada

Se o objetivo for conversacao diaria:
- usar `say premium` como modo rapido
- manter `XTTS` como modo qualidade

Se o objetivo for 100% local e mais previsivel:
- testar `Piper` como modo rapido
- manter `XTTS` como modo qualidade
