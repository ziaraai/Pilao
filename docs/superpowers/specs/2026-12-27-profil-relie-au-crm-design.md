# Profil complété et relié au CRM (P2-06 quater, lot 2)

Deuxième lot des « informations réutilisables pour chaque appel d'offres » (plan et maquette
validés par l'utilisateur le 27 décembre 2026). Une information est donnée une fois ; Pilao la
reprend dans le mémoire, les listes et les formulaires.

## Ce que l'entreprise voit

- **Profil, Moyens** : « Encadrement » (responsable de chantier, suppléant, chef d'équipe : nom,
  fonction, expérience, diplômes, trois chantiers, CV), « Moyens humains » (avec le statut),
  « Moyens matériels » (marque, modèle, bruit, dernière vérification, propriété ou location),
  « Produits d'entretien » (marque, référence, usage, norme ou écolabel, fiche de sécurité).
- **Profil, Engagements** : délai de reprise, remplacement d'un absent, renfort, déchets
  valorisés, bruit, et d'autres au choix ; puis « Autres informations » (un titre, un texte).
- **Profil, Références** : surface, secteur, contact, accord du client pour être cité.
- **Profil, Chiffre d'affaires** : la part de l'activité, demandée par le DC2.
- **Coffre-fort** : « Attestation d'une personne » (SST, CACES, travail en hauteur…) avec son
  titulaire. Expirée, elle n'est plus citée et l'entreprise est prévenue comme pour les autres.
- **En haut du profil** : « Ces 8 informations servent dans presque tous les appels d'offres »,
  avec ce qui est fait ; « Plus tard » la replie.

## Une seule source

Avec le module CRM, le stock, l'équipe, les contrats et les chantiers sont la source.

1. Le profil **propose** ce qu'il trouve dans le CRM ; rien n'y entre sans un clic. « Ne pas
   reprendre » s'en souvient (`profile_source_dismissals`).
2. Une ligne reprise garde son lien (`crm_product_id`, `crm_qualification`, `crm_contract_id`,
   `crm_project_id`) et dit d'où elle vient. Elle ne se corrige que dans le CRM.
3. Un changement dans le CRM est écrit aussitôt dans la ligne liée : le mémoire et les documents
   lisent toujours le profil, une seule table à lire. Un document déjà fait ne bouge pas.
4. Une machine archivée quitte le profil. Une ligne du profil de même nom est liée, pas doublée,
   et ses précisions complètent l'article.
5. Sans CRM, tout se saisit dans le profil. Si le module est activé plus tard, le stock propose de
   reprendre les machines et les produits du profil ; s'il est éteint, les lignes restent et se
   corrigent de nouveau dans le profil.
6. Une référence reprise d'un contrat ou d'un chantier se complète dans le profil (surface,
   secteur, contact) ; ce qui vient du contrat suit le contrat tant que l'entreprise ne l'a pas
   changé.

## Règles

- Rien d'inventé : ce qui manque reste `[À COMPLÉTER : …]`.
- Une personne n'est nommée, et son CV joint, que si l'entreprise a coché son accord ; sinon
  seulement la fonction et l'expérience. Ni adresse ni date de naissance ne sont demandées.
- Les attestations sont données en nombres (« 3 agents SST »), jamais avec les noms.
- Un client qui refuse d'être cité sort des références proposées ; un contact n'est écrit qu'avec
  son accord.
- « Voit les prix » cache aussi le chiffre d'affaires et les montants des références, à l'écran,
  chez l'assistant et dans les fichiers qui les contiennent (DC2, liste des références, ZIP). Le
  texte du mémoire reste lisible : c'est le travail de la personne qui le rédige.
- Un engagement donné dans le profil est déjà accepté : le mémoire ne redemande pas de le valider.
- CV et attestations de personnes ne partent dans le ZIP que si le règlement les demande.

## Données (migration 0066)

- `company_people`, `company_products`, `company_facts`, `profile_source_dismissals` (toutes avec
  `org_id`) ; colonnes ajoutées à `equipment`, `human_resources`, `company_references`,
  `company_profiles`, `crm_products`, `crm_agents`, `compliance_documents`.

## Hors de ce lot

L'étape « À remplir » (lot 3), la lecture d'une photo, d'une fiche ou d'un CV (lot 4).
