# Le remplissage rapide (P2-06 sexies, lot 4)

Quatrième et dernier lot des « informations réutilisables pour chaque appel d'offres » (plan
validé par l'utilisateur le 27 décembre 2026). Remplir le profil sans taper : une photo, un
fichier, ou un Word donné à quelqu'un d'autre.

## Ce que l'entreprise voit

### Lire une photo ou un fichier

- **Matériel** : « Photographier la plaque » (ou déposer la fiche technique). Pilao propose le
  nom, le type, la marque, le modèle et le bruit.
- **Produits d'entretien** : « Déposer les fiches de sécurité » (plusieurs à la fois) ou
  photographier l'étiquette. Pilao propose le produit, la marque, la référence, l'usage, la norme
  et la date de la fiche ; la fiche est jointe au produit.
- **Encadrement** : « Lire un CV ». Pilao propose le nom, le poste, l'expérience, les diplômes et
  trois chantiers. Jamais d'adresse, de date de naissance, de téléphone ni d'e-mail.
- Le formulaire habituel s'ouvre déjà rempli, à côté de « Voir le fichier ». Ce qui est à vérifier
  est en jaune, avec la raison. Rien n'entre dans le profil sans « Enregistrer ».
- Un produit ou une machine déjà dans le profil n'est pas ajouté deux fois : Pilao propose de
  compléter la ligne qui existe.
- Les mêmes boutons sont dans l'article du **Stock** (CRM) et dans l'étape **À remplir**.

### Demander à quelqu'un

- « Faire remplir par quelqu'un », dans l'étape À remplir et dans le profil : un **Word à cases
  jaunes**, avec seulement ce qui manque. On l'envoie comme on veut (Pilao n'écrit à personne).
- Le Word rempli est déposé au même endroit : Pilao montre chaque réponse lue, on décoche ce qu'on
  ne veut pas, on enregistre. Une case laissée vide reste à compléter.

## Choix

| Question | Choix | Pourquoi |
|---|---|---|
| Une lecture par fichier ou une seule pour tous ? | Un fichier = une machine, un produit. Les photos d'un CV vont ensemble | On photographie dix machines à la suite ; un CV a deux pages |
| Lire tout de suite ou en arrière-plan ? | En arrière-plan (`profile_reads`), comme les devis importés | Un téléphone sur un chantier perd le réseau |
| Combien ? | 0 crédit, réglable dans l'administration, comme la lecture des attestations | Remplir le profil ne doit pas faire hésiter |
| Le Word est-il lu par l'IA ? | Non, par des règles : la question à gauche, la case à droite | Exact, gratuit, et une réponse n'est jamais réécrite |
| Et si le Word a été retouché ? | Une question qu'on ne reconnaît plus est montrée, jamais perdue en silence | |

## Règles

- **Rien d'inventé.** Dans un fichier qui a du texte, une marque, un modèle, un bruit, une norme,
  une date ou un nom que le texte ne contient pas est jeté. Sur une photo, tout est « à vérifier ».
- **L'expérience est calculée par Pilao** depuis la première année écrite dans le CV, et le dit.
- **Une personne** : seulement l'utile. Une adresse, un téléphone, un e-mail ou une date de
  naissance lus par erreur sont retirés ; si le CV en montre, Pilao prévient avant de le donner à
  un acheteur. L'accord d'être nommé n'est jamais coché par Pilao.
- **Une seule source** : la ligne qui vient du stock est complétée dans le stock.
- Une photo de plaque ou d'étiquette sert à lire, elle n'est pas gardée. Une fiche (PDF, Word) et
  un CV restent joints à leur ligne. Une lecture jamais enregistrée est effacée, avec son fichier,
  après 7 jours.
- « Voit les prix » : le Word fait par un compte qui ne voit pas les prix ne demande ni chiffre
  d'affaires ni montant, et ceux d'un Word rempli par quelqu'un d'autre lui sont refusés.
- Le Word ne demande jamais la signature, la déclaration sur l'honneur ni un RIB.

## Serveur

- `app/domain/quick_read.py` : ce que l'IA a lu (`SheetRead`), contrôlé contre le texte
  (`checked`), et la ligne du profil qui parle de la même chose (`same_line`).
- `prompts/lecture_fiche.md`, tâche d'IA `profile_read` (modèle qui voit les images).
- Table `profile_reads` (migration 0068) : fichier, sorte (`equipment`, `product`, `person`), état,
  ce qui a été lu. `app/services/profile_reads.py`, tâche `read_sheet`.
- Routes `/profile/reads` : déposer, lister, relancer, enregistrer, écarter.
- `app/domain/ask_form.py` (questions et tableaux du Word), `app/exports/ask_form_docx.py` (le
  faire), `app/documents/ask_form.py` (le relire), `app/services/ask_form.py` (ce qui manque, et
  l'enregistrer).
- Routes `/bids/{id}/to-fill/word` et `/profile/word` : le Word, sa lecture, l'enregistrement.
- Assistant : une photo d'étiquette, une fiche, un CV ou le Word rempli donnés dans la
  conversation (`place_files`), après un « oui » ; « fais-moi le Word à faire remplir ».

## Pas dans ce lot

- Envoyer le Word par e-mail depuis Pilao : il part de votre boîte habituelle.
- Lire un Word rempli à la main puis photographié.
