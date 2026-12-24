# Importer un devis (Excel, PDF, Word ou photo)

Demande du 24/12 : une entreprise a d'anciens devis (Excel, papier) et veut les retrouver dans Pilao sans les retaper. Depuis la fenêtre des devis d'abord, dans l'assistant ensuite.

## But

Déposer un devis existant, vérifier d'un coup d'œil ce que Pilao a lu, l'enregistrer : le devis est dans « Devis », son client dans « Clients ».

Hors lot : importer des factures, un dossier entier de devis en une fois sans relecture, un devis reçu d'un fournisseur.

## Façons étudiées

1. **Garder seulement le fichier** (rangé chez le client, rien de lu) : rapide, mais ni montant, ni relance, ni copie. Écartée.
2. **Lire et enregistrer sans relecture** : un chiffre mal lu sur une photo entrerait dans les statistiques. Écartée.
3. **Lire, montrer à côté du fichier, enregistrer d'un clic** : retenue. C'est la règle de Pilao (un brouillon à relire).

## Ce que voit la personne

- « Importer un devis » : dans la liste des devis et dans « Nouveau devis ». Glisser un fichier, le choisir, ou « Prendre une photo ». Plusieurs photos déposées ensemble sont les pages d'un même devis ; plusieurs Excel, PDF ou Word sont des devis différents.
- La lecture dure quelques secondes ; on peut partir, le devis attend dans « À relire ».
- La relecture : le fichier d'un côté, de l'autre le client, l'objet, le numéro, la date, la validité, les lignes, la TVA, les totaux. En jaune : ce qui n'a pas été lu ou ne tombe pas juste (quantité × prix, somme des lignes, total écrit).
- Le client : « Déjà dans vos clients » (même SIRET, sinon même nom, sinon même e-mail) ou « Nouveau client », modifiable. Une fiche existante n'est complétée que dans ses cases vides.
- Où en est ce devis : brouillon (par défaut), envoyé, accepté ou perdu.
- « Enregistrer le devis » : il entre dans la liste avec son numéro et sa date d'origine, le fichier d'origine joint. Pilao en fait aussi son Word et son PDF, comme pour tout devis.

## Règles

- Rien d'inventé : une case illisible reste vide. Quand le fichier a du texte, un numéro, un SIRET, un e-mail ou un montant qui n'y est pas écrit n'est pas gardé. Sur une photo, tout ce que le calcul ne confirme pas est à vérifier.
- L'entreprise n'est jamais son propre client. Un devis au nom d'une autre entreprise est signalé.
- Un numéro déjà pris est dit à la relecture, et refusé à l'enregistrement.
- Le numéro proposé ensuite suit le devis le plus récent **par sa date**, jamais un ancien devis importé après coup.
- Deux taux de TVA, une remise : le HT est juste, l'écart est dit, le fichier d'origine fait foi.
- Droits : module CRM et « Voit les prix ». `org_id` partout. Coût : 1 crédit par devis lu, réglable dans l'administration ; rendu si la lecture échoue.
- Un import jamais enregistré est effacé avec son fichier au bout de 30 jours.

## Construction

- Table `quote_imports` (fichier, état, ce qui a été lu, alertes, devis créé) ; `quotes.source_file_id`, `quotes.dated_on`.
- `app/domain/quote_import.py` (ce qui est gardé, calculs, alertes, client retrouvé), `app/services/quote_import.py`, `prompts/lecture_devis.md`, tâche d'IA `quote_import` (modèle qui voit les images).
- Routes `/crm/quote-imports` ; écrans `/crm/devis/importer` et `/crm/devis/importer/[id]`.
- L'assistant (lot suivant) passe par les mêmes services.
