# Skills Aprendidas

Esta pasta e reservada para skills criadas pelo proprio Jarvis de forma controlada.

Regras:
- skills aprendidas ficam isoladas das skills manuais
- o criador automatico so pode gerar `response.speak` e `browser.open`
- `browser.open` exige dominio dentro da policy e confirmacao na execucao
- `shell`, `browser.click`, `submit` e automacoes perigosas continuam fora do criador automatico

Exemplos de pedidos validos:

1. Skill de resposta:

   `Jarvis, cria uma skill: quando eu disser "qual a boa", responda "Tudo certo por aqui. Pronto para trabalhar no workspace."`

2. Skill para abrir o Safari com abas seguras:

   `Jarvis, cria uma skill: quando eu disser "abrir pesquisa", abra o Safari com https://www.wikipedia.org, https://github.com e https://www.irs.gov`

3. Skill curta com frase de gatilho:

   `Jarvis, aprenda isso: quando eu disser "bom dia jarvis", responda "Bom dia. Ja deixei o workspace pronto para comecar."`

Formato recomendado:

`Jarvis, cria uma skill: quando eu disser "<gatilho>", responda "<fala>"`

ou

`Jarvis, cria uma skill: quando eu disser "<gatilho>", abra o Safari com <url1>, <url2>, <url3>`

Observacao:
- se um gatilho ja existir em outra skill, o criador deve recusar para evitar redundancia
- se o dominio nao estiver na policy, o criador deve recusar para evitar brechas
