# Assistant vocal, lot 1 : le droit « voit les prix », la recherche, les filtres dans les adresses

Premier des quatre lots de l'assistant vocal (maquette approuvée le 22/12 : « oui » à « je commence le lot 1, sans rien
mettre en ligne »). Il sert aussi sans l'assistant : tout y est utile à la main.

## 1. But, et ce que ce n'est pas

- **But** : le gérant donne un compte à une personne du bureau sans lui montrer les prix ; chacun retrouve un devis, un
  contrat, un chantier ou une commande par un nom ou une date ; chaque liste filtrée a son adresse, que l'assistant
  ouvrira telle quelle.
- **Réussi quand** : avec un compte sans le droit, aucune réponse du serveur ne contient un montant de l'entreprise,
  même en appelant l'API à la main ; et rien ne change pour les comptes existants.
- **Ce que ce n'est pas** : pas d'autres droits (par module, par client) ; pas de voix ni d'IA dans ce lot ; pas de
  recherche dans le texte des documents.

## 2. Le droit

- `users.sees_prices`, vrai au départ pour tous les comptes, existants et nouveaux. **Un administrateur voit toujours
  les prix**, quelle que soit la case.
- Réglé par un administrateur dans Profil › Utilisateurs : une case « Voit les prix » par collaborateur, et sur
  l'invitation. Changement noté dans le journal (`set_sees_prices`). Il s'applique à la requête suivante.
- **Ce que le droit couvre** : ce que l'entreprise facture, paie et gagne. Devis, factures, commandes, fournisseurs,
  prix des contrats, coûts, marges, chiffre d'affaires du CRM, statistiques, fichiers de prix, taux et « Ma liste de
  prix », montant de l'offre déposée.
- **Ce qu'il ne couvre pas** : les montants publiés par un acheteur (annonces) et ceux que l'entreprise déclare aux
  acheteurs (références, chiffre d'affaires du DC2) : ils sont dans les documents que cette personne prépare. L'écran
  des utilisateurs le dit.

## 3. Approches

1. **Routes fermées, et un masque central sur le reste** (retenue). Les écrans de prix répondent 403 ; sur les autres,
   toute clé en `_cents` ou `_bp` part vide, à la sortie de l'API, pour un compte sans le droit. Une sortie ajoutée
   demain est masquée sans y penser. Les champs de prix d'une fiche modifiée par ce compte gardent leur valeur.
2. Masquer dans chaque service : lisible sur place, mais un oubli montre un prix. Écartée.
3. Fermer tout le CRM à ces comptes : simple, mais la personne au planning n'a plus rien. Écartée.

## 4. Sans le droit, écran par écran

| Écran | Ce qui se passe |
|---|---|
| Devis, Factures, Commandes et fournisseurs, Statistiques | hors du menu ; par l'adresse : « Réservé aux comptes qui voient les prix. Demandez à un administrateur. » ; API : 403 `prices_hidden` |
| Tableau de bord du CRM | plus de montants ; « À traiter » ne garde que ce que la personne peut faire (préavis, passages, articles à compter, manques) |
| Clients | liste et fiche sans montants ; le devis reste dans l'historique, sans lien |
| Contrats | liste et fiche sans prix ; rythme, passages et « à emporter » modifiables ; créer ou modifier le contrat : fermé (le prix en fait partie) |
| Chantiers | tout, sauf coûts, marge, commandes et factures ; « Planifier depuis un devis » : fermé |
| Équipe, Stock | modifiables ; coûts et prix de vente absents de l'écran, et **gardés** par le serveur quand la fiche est modifiée |
| Heures (paie) | les heures et leur export, sans le coût |
| Dossier d'appel d'offres | pas d'étape Prix ; si le bordereau n'est pas rempli, la dernière étape le dit ; montant de l'offre absent |
| Consultation | les documents reçus ; prix et devis : fermés |
| Profil | « Ma liste de prix », taux, Facturation : fermés |
| Fichiers | un devis, une facture, une commande ou un fichier de prix rempli ne se télécharge pas, même avec son identifiant |

L'agent sur son téléphone ne voit déjà aucun prix : rien ne change.

## 5. La recherche

- `q` sur devis, contrats, chantiers, commandes, comme sur clients et factures. Sans accent ni majuscule, et **chaque mot
  suffit dans n'importe quel ordre** (« vitres dupont » trouve « Dupont SA, Nettoyage des vitres »).
- `from` et `to` (jours compris) : devis (date du devis), factures (date d'émission), commandes (date de commande),
  chantiers (un passage non annulé dans la période).
- `GET /crm/search?q=` : une seule question, les fiches de tous les types (clients, contrats, chantiers, devis, factures,
  commandes, dossiers, agents, articles) avec un titre, une ligne de détail et leur adresse. Sans le droit : ni devis, ni
  facture, ni commande. Une barre « Rechercher » sur le tableau de bord du CRM s'en sert.

## 6. Les filtres dans l'adresse

`?filtre=`, `?q=`, `?du=`, `?au=` sur Clients, Devis, Contrats, Chantiers, Commandes, Factures ; `?annee=` sur
Statistiques ; `?q=` sur Stock. Un rechargement, « Précédent » ou un lien gardent la liste telle quelle. Une valeur
inconnue est ignorée.

## 7. Mes choix, à corriger si besoin

- Une seule case, pas un tableau de droits : c'est ce qu'il faut à l'assistant et au bureau.
- Les fournisseurs suivent les commandes (fermés) : ils ne servent qu'à commander.
- Les compteurs en tête de liste ne suivent ni la recherche ni les dates, comme aujourd'hui avec les étapes.
- Le compte sans le droit peut créer un agent ou un article ; il ne peut pas en fixer le coût.
