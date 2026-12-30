"""An invented memoir, to show each look (ADR-108): the pictures of the choice are made of it."""

from datetime import date, datetime

from app.domain.memoir_layout import Layout, Template
from app.exports.memoir_docx import Chapter, MemoirExportData, RequirementRow

_TEAM = """## 1. Moyens humains

Une équipe fixe de sept personnes suit le chantier du premier au dernier jour. Le chef d'équipe \
reçoit chaque zone avec le conducteur de travaux, puis la rend nettoyée, avec une fiche signée.

### L'équipe du chantier

| Poste | Nombre | Ce qu'il fait ici |
|---|---|---|
| Chef d'équipe | 1 | Reçoit et rend chaque zone, tient le planning |
| Agent de nettoyage | 4 | Dépoussiérage, sols, vitres et sanitaires |
| Agent remplaçant | 2 | Remplace un absent sous 24 heures |

### Une semaine type

- **Lundi** : visite de la zone avec le conducteur de travaux, réserves notées.
- **Du mardi au jeudi** : nettoyage pièce par pièce, du haut vers le bas.
- **Vendredi** : contrôle, reprises, fiche signée et remise des clés.

### Nos engagements

- Remplacer un agent absent sous 24 heures : le nom figure sur la feuille de présence.
- Rendre chaque zone avec sa fiche de contrôle signée."""

_PLANNING = """## 2. Planning et phasage

Les zones sont livrées l'une après l'autre. Le hall reste ouvert au public : il est nettoyé \
avant 8 heures.

### Planning par zone

| Zone | Début | Fin | Jours ouvrés | Surface |
|---|---|---|---|---|
| Hall et accueil | 04/01/2027 | 15/01/2027 | 10 | 180 m² |
| Consultations | 18/01/2027 | 12/02/2027 | 20 | 640 m² |
| Pharmacie | 08/02/2027 | 05/03/2027 | 20 | 310 m² |
| Locaux du personnel | 08/03/2027 | 19/03/2027 | 10 | 150 m² |

### Nos engagements

- Commencer chaque zone le jour prévu, confirmé par écrit cinq jours avant."""


def example(template: Template) -> MemoirExportData:
    return MemoirExportData(
        company="Exemple Propreté",
        tender_title="Nettoyage de fin de chantier de la maison de santé",
        buyer="Commune d'Exemple",
        reference="2027-01",
        lot="Lot 8 : Nettoyage",
        version=1,
        exported_at=datetime.combine(date(2027, 1, 4), datetime.min.time()),
        chapters=[
            Chapter("1. Moyens humains", _TEAM),
            Chapter("2. Planning et phasage", _PLANNING),
        ],
        requirements=[
            RequirementRow("CCTP-1", "Dépoussiérage de toutes les surfaces", "1. Moyens humains"),
            RequirementRow("CCTP-2", "Livraison par zone", "2. Planning et phasage"),
        ],
        brand_color="#1f4e79",
        company_lines=["12 rue des Lilas, 69003 Lyon", "04 00 00 00 00 · contact@exemple.fr"],
        layout=Layout(template),
    )
