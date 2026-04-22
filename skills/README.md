# Skills do Jarvis

Esta pasta guarda **skills** — receitas declarativas que o Jarvis executa em etapas,
pedindo confirmacao explicita antes de qualquer acao sensivel (login, clique em
Submit, comando shell, etc.).

## Conceito

Cada skill e um arquivo `.toml` com:

- `[skill]` — metadados (nome, descricao, lista de acoes que exigem OK do usuario)
- `[[step]]` — passos na ordem em que devem rodar

O runner abre o navegador **visivel** por padrao, entao voce ve cada clique
acontecendo. Nenhuma credencial e armazenada em texto claro no arquivo: use o
**Keychain do macOS**.

## Rodar uma skill pelo chat

No chat do Jarvis digite:

    /skill                         -> lista skills
    /skill run navegar_e_ler       -> roda a skill pelo nome
    /skill help                    -> ajuda

## Guardar credencial no Keychain

```bash
security add-generic-password -s jarvis-skills -a meu_site_user  -w "seu_usuario"
security add-generic-password -s jarvis-skills -a meu_site_senha -w "sua_senha"
```

Na skill voce usa:

```toml
value_from = "keychain:meu_site_senha"
```

## Acoes suportadas

| Acao               | Descricao                                               |
|--------------------|---------------------------------------------------------|
| `browser.open`     | Navega ate uma URL                                      |
| `browser.fill`     | Preenche input/textarea                                 |
| `browser.click`    | Clica em elemento (sensivel por padrao)                 |
| `browser.press`    | Pressiona tecla (Enter, Tab, etc.)                      |
| `browser.wait_for` | Espera um seletor aparecer                              |
| `browser.extract`  | Extrai texto/atributo e salva no contexto               |
| `browser.screenshot` | Salva PNG da pagina                                   |
| `confirm`          | Pausa e espera OK do usuario                            |
| `shell`            | Executa comando shell (sensivel)                        |
| `log`              | Manda mensagem ao chat                                  |
| `set_var`          | Seta variavel no contexto da skill                      |
| `keychain.get`     | Le um segredo para o contexto                           |

## Interpolacao

Voce pode usar variaveis do contexto com chaves: `"Ola, {nome}"` sera substituido
por `context['nome']`.

`value_from` aceita:
- `keychain:<nome>` — le do Keychain
- `env:<VAR>` — le de variavel de ambiente
- `context:<chave>` — usa algo extraido em step anterior

## Boas praticas

1. **Nunca cole senha em texto claro** — use Keychain.
2. **Sempre tenha um `confirm` antes do `browser.click` de Submit.**
3. **Sites mudam** — mantenha seletores robustos (id, nome, data-testid).
4. **Teste primeiro em site de teste** antes de rodar em banco/corretora.
5. **Evite pedir ao LLM para escolher acao de login sozinho** — o LLM pode ser
   enganado por texto injetado na pagina. Skills sao passos determiniticos.

## Criar sua primeira skill

1. Copie `_exemplos/login_template.toml` para `skills/meu_login.toml`.
2. Ajuste a URL e os seletores CSS (inspecione pelo Chrome DevTools).
3. Guarde as credenciais no Keychain (comandos acima).
4. No chat: `/skill run meu_login`.

## Seguranca — o que o Jarvis NAO faz

- Nao grava senha em disco.
- Nao executa skill sem um OK inicial seu.
- Nao clica em Submit sem confirmar (configuravel via `requires_confirm`).
- Nao roda shell sem confirmar.
