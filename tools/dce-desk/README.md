# Pilao DCE

Le programme pour Windows de l'administration de Pilao (ADR-105). Sur un site à captcha, une personne tape le code de l'image ; le programme télécharge ensuite les fichiers du DCE, les range et les envoie à Pilao, puis ouvre l'annonce suivante.

Il ne lit, ne résout et ne contourne aucun captcha, respecte le robots.txt de chaque site et ne cache pas qu'il est un navigateur piloté. Il laisse deux minutes entre deux DCE d'un même site et dix secondes entre deux pages ; un site qui lui ferme la porte n'est plus ouvert avant son accord.

```bash
uv sync
uv run python -m pilao_dce                    # ouvre le programme (Edge ou Chrome)
uv run pytest -n 4                            # vrai navigateur, faux sites, faux Pilao
uv run ruff check . && uv run black --check . && uv run mypy
uv run pyinstaller --noconfirm Pilao-DCE.spec # dist/Pilao-DCE.exe, à faire sur Windows
```

- `PILAO_DCE_ADDRESS` : un autre Pilao (`http://localhost:8000`), pour les essais.
- `PILAO_DCE_BROWSER` : un navigateur précis, sans fenêtre, pour les essais.
- `--essai` : ouvre, affiche, se ferme ; c'est la vérification du `.exe` par GitHub.

Conception : `docs/superpowers/specs/2026-12-28-programme-dce-windows-design.md`.
