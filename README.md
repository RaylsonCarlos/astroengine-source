# AstroEngine

API HTTP de cálculos astrológicos (mapa natal) construída sobre o
[Swiss Ephemeris](https://www.astro.com/swisseph/).

Este repositório publica o **código-fonte correspondente** de cada versão do serviço, como exige a
GNU AGPL v3 (seção 13). Cada tag `vX.Y.Z` é exatamente o código que roda naquela versão.

## Construir e rodar

Com Docker (a imagem já inclui as efemérides e a base de cidades):
```bash
docker build -t astroengine .
uv run python scripts/new_api_key.py meu-cliente   # mostra a chave e a entrada <hash>
docker run -p 8000:8000 -e ASTROENGINE_API_KEYS='meu-cliente:<hash>' astroengine
```

Sem Docker (Python 3.12, [uv](https://docs.astral.sh/uv/), gcc e g++):
```bash
uv sync
uv run python scripts/fetch_ephemeris.py
uv run python scripts/build_geodb.py
ASTROENGINE_AUTH=disabled uv run uvicorn astroengine.main:app
```

A documentação da API fica em `/docs` na própria instância. As opções de configuração são as
variáveis `ASTROENGINE_*` definidas em `src/astroengine/config.py`.

## Licença

[GNU AGPL v3 ou posterior](LICENSE). Se você disponibilizar este serviço pela rede, com ou sem
modificações, precisa oferecer o código-fonte da versão que roda a quem o usa. Aponte
`ASTROENGINE_SOURCE_URL` para ele (aparece em `/source`). Veja [`NOTICE`](NOTICE) para os
componentes de terceiros (Swiss Ephemeris, GeoNames).
