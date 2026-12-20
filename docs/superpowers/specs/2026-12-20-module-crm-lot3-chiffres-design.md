# Module CRM, lot 3 : Chiffres (factures, paiements, statistiques, heures pour la paie)

Date : 20/12/2026. Statut : conception à valider par l'utilisateur.
S'appuie sur les lots 1 (ADR-058) et 2 (ADR-059), en ligne. Référence : les 52 écrans de la démo Paperfix
(page privée « Démo Paperfix : captures d'écran », 20/12). On s'en inspire, on ne copie ni le code, ni les
textes, ni le dessin. Consigne de l'utilisateur : « il s'inspire de ça et fait de la meilleure façon ».

## 1. Intention

Les lots 1 et 2 vendent le travail et le font. Le lot 3 sert à **être payé** et à **savoir ce qu'on gagne** :

- facturer sans ressaisir : la facture naît du contrat, du devis accepté, du chantier ou des heures pointées ;
- suivre ce qui reste à encaisser et relancer en un clic ;
- voir le chiffre d'affaires, la marge réelle et les heures de l'année ;
- donner au comptable et à la paie ce qu'ils demandent chaque mois.

**Mieux que Paperfix.**
- Paperfix ne facture que « au temps passé » (heures et matériaux). Pilao facture aussi un contrat chaque mois
  (brouillon préparé tout seul) et un devis accepté par acompte, situation et solde.
- Un marché public gagné (ADR-058) donne une facture prête pour **Chorus Pro** (numéro d'engagement, code
  service, fichier Factur-X).
- Chaque facture est produite en **Factur-X** (PDF lisible + données structurées) : prête pour la facture
  électronique, obligatoire à l'émission pour les PME au 1er septembre 2027 (réception obligatoire depuis
  le 1er septembre 2026), sans rien changer le jour venu.
- Les heures pour la paie sont séparées en heures normales, de nuit, du dimanche et des jours fériés, lues dans
  les pointages des agents.
- Un export pour le comptable (ventes et encaissements) en plus des exports Excel.

**À ne jamais faire (anti-objectifs).**
- Modifier ou supprimer une facture émise. Une erreur se corrige par un avoir.
- Laisser un trou dans la numérotation des factures.
- Envoyer un e-mail à un client sans un clic de l'utilisateur (ni facture, ni relance).
- Inventer une mention légale de l'entreprise : une mention obligatoire manquante (n° de TVA, IBAN…) bloque
  l'émission avec « À compléter » et le lien vers le Profil (règle 1 du projet).
- Montrer une facture, un prix ou une marge à un agent.

## 2. Approches étudiées

| Approche | Ce qu'elle donne | Ce qu'elle coûte |
|---|---|---|
| **A. Factures dans Pilao, en Factur-X ; plateforme agréée branchée plus tard** (retenue) | tout est relié (contrat, devis, chantier, heures, paiements) ; les statistiques reposent sur les vraies factures ; rien à refaire en 2027 | Pilao porte les règles de facturation (numérotation, mentions, inaltérabilité) |
| B. Pilao prépare, un logiciel de facturation externe émet | pas de règles de facturation à porter | un abonnement de plus pour le client, ressaisie ou connecteur par logiciel, plus de lien facture ↔ chantier ; contraire au « tout en un » voulu |
| C. Raccorder dès maintenant une plateforme agréée | conforme 2027 dès le lot 3 | choix d'un partenaire, contrat, clés ; rien de tout cela n'existe aujourd'hui ; l'émission n'est obligatoire qu'en 2027 |

Choix : **A**, l'utilisateur ayant laissé la manière de faire à Claude (« fais de la meilleure façon »). Le
raccordement à une plateforme agréée et le dépôt automatique sur Chorus Pro deviennent une question ouverte.

## 3. Ce qui existe et ce qui manque

- **Devis** : lignes (libellé, unité, quantité, prix, coût), un taux de TVA par devis, total HT, numéro
  D-AAAA-NNNN, document Word et PDF (`app/exports/quote_docx.py`). → la facture réutilise ce constructeur.
- **Contrats** : prix par an, facturation mensuelle, trimestrielle ou annuelle, dates. Manque : facturer en
  début ou en fin de période, numéro d'engagement et code service d'un acheteur public.
- **Chantiers** : devis lié, heures pointées, produits utilisés (coût seulement). Manque : prix de vente
  d'un produit.
- **Profil** : nom, SIRET, adresse, téléphone, e-mail, signataire, taux horaire, coût chargé. Manque, pour
  une facture : n° de TVA intracommunautaire, forme juridique et capital, ville du RCS ou du RM, IBAN et BIC,
  délai de paiement, taux des pénalités de retard, régime de TVA (normal ou franchise), option pour la TVA
  sur les débits, médiateur de la consommation, assureur (BTP).
- **Clients** : genre (entreprise, acheteur public, particulier), SIRET, adresse, e-mail. Manque : n° de TVA
  du client (facultatif).
- **E-mails** : Pilao n'envoie que des e-mails texte sans pièce jointe. → pièce jointe et « répondre à ».

## 4. Le menu du CRM

Tableau de bord, Planning, Clients, Devis, Contrats, Chantiers, **Factures**, **Statistiques**, Équipe.
Les heures pour la paie entrent dans Équipe (onglet « Heures »).

## 5. Factures (`/crm/factures`)

### 5.1 D'où vient une facture

| Source | Ce que Pilao prépare |
|---|---|
| **Contrat** | une facture par période selon la facturation du contrat (mois, trimestre, année) : prix par an × part de la période, au prorata des jours pour une période entamée (début ou fin du contrat). Le brouillon est préparé chaque nuit pour les périodes dues : en fin de période par défaut (« terme échu »), en début si le contrat le dit (« terme à échoir »). Une ligne de rappel sous le total : « n passages faits du … au … » |
| **Devis accepté** (avec ou sans chantier) | « Facturer » propose : **acompte** (pourcentage ou montant), **situation** (pourcentage d'avancement global), **solde** (ce qui reste). Acompte et situation tiennent en une ligne (« Acompte de 30 % du devis D-2026-0004 ») ; le solde reprend les lignes du devis (sans les options) puis une ligne négative par facture déjà émise. Le tableau « Convenu · Déjà facturé · Reste à facturer » est toujours visible |
| **Chantier au temps passé** | les heures pointées × taux horaire (celui du devis, sinon du Profil) et les produits utilisés × prix de vente (celui du produit, sinon coût × (1 + majoration du Profil)) |
| **Facture libre** | des lignes saisies ou reprises de « Ma liste de prix », comme un devis |

Un **avoir** annule une facture émise (toutes ses lignes en négatif), lié à elle.

Règles des contrats : un brouillon seulement pour un contrat actif, jamais pour une période après sa fin ; un
contrat en pause la nuit du calcul n'en reçoit pas (l'utilisateur peut en créer un à la main) ; jamais deux
factures pour la même période d'un contrat, sauf après un avoir. Une ligne sans prix (produit sans prix de
vente ni coût) est signalée dans le brouillon, sans bloquer l'émission.

### 5.2 Les états

```
brouillon ──Émettre──► émise ──(e-mail ou « Marquer comme envoyée »)──► envoyée
                         │                                                │
                         └──────────── paiements ──► payée en partie ──► payée
                         └── « Annuler par un avoir » ──► annulée
en retard : envoyée ou émise, non payée, échéance passée (calculé, pas un état enregistré)
```

- **Brouillon** : tout se modifie (lignes, TVA par ligne, dates, textes), il n'a pas de numéro, il se supprime.
- **Émettre** : vérifie les mentions obligatoires (§5.4), donne le numéro, fige la facture (lignes, montants,
  identités de l'entreprise et du client copiées telles quelles), produit le PDF Factur-X. Plus rien ne change.
- **Corriger une facture émise** = « Annuler par un avoir » puis « Copier en brouillon ».

### 5.3 Numérotation

- `F-AAAA-NNNN`, continue par entreprise et par année, donnée à l'émission (un brouillon supprimé ne laisse
  pas de trou). Avoirs : `AV-AAAA-NNNN`.
- Une entreprise qui vient d'un autre logiciel règle dans le Profil le **numéro de la prochaine facture** et
  son préfixe. Ce numéro ne peut que monter au-dessus du dernier émis dans Pilao.
- Deux émissions en même temps ne prennent jamais le même numéro (verrou par entreprise, comme les crédits).

### 5.4 Ce qu'une facture porte

Mentions vérifiées à l'émission (liste à confirmer sur entreprendre.service-public.gouv.fr au moment du plan) :

- **l'entreprise** : nom, forme juridique et capital, adresse, SIREN/SIRET, RCS ou RM et ville, n° de TVA
  intracommunautaire (sauf franchise), téléphone, e-mail ;
- **le client** : nom, adresse, SIREN pour une entreprise ou un acheteur public, n° de TVA s'il est connu ;
  l'adresse d'intervention si elle diffère ;
- numéro, date d'émission, date ou période de la prestation, nature « Prestation de services » ;
- lignes : désignation, quantité, unité, prix unitaire HT, taux de TVA, total HT ; totaux par taux de TVA,
  total HT, TVA, TTC ;
- échéance, conditions de paiement, taux des pénalités de retard, « Pas d'escompte pour paiement anticipé »,
  indemnité forfaitaire de 40 € pour frais de recouvrement (client professionnel ou public) ;
- selon le cas : « TVA acquittée sur les débits » ; « TVA non applicable, art. 293 B du CGI » ;
  « Autoliquidation » (sous-traitance BTP, choisie sur la facture) ; le médiateur de la consommation pour un
  particulier ; l'IBAN ;
- acheteur public : n° d'engagement et code service (repris du contrat ou du chantier, modifiables).

Une mention de l'entreprise manque → « Émettre » est refusé avec la liste « À compléter » et les liens vers
le Profil. Une mention du client manque (SIREN d'une entreprise) → même chose, lien vers la fiche client.

### 5.5 Le fichier

PDF/A-3 avec les données Factur-X (profil EN 16931) intégrées, produit par le constructeur Word → PDF déjà en
place. Nom : `Facture F-2026-0001 - Client.pdf`. Le même fichier sert pour l'e-mail, le téléchargement et le
dépôt sur Chorus Pro. Les fichiers des factures émises sont gardés 10 ans.

### 5.6 Envoyer, encaisser, relancer

- **Envoyer** : une fenêtre préremplie (à : e-mail du client ou d'un contact ; objet ; message) que
  l'utilisateur relit ; le PDF est joint ; « répondre à » l'e-mail de l'entreprise ; une copie part à
  l'entreprise. Expéditeur affiché « Nom de l'entreprise via Pilao ». Pilao garde la date et l'adresse.
  « Marquer comme envoyée » pour une facture remise autrement (papier, Chorus Pro).
- **Acheteur public** : « Déposer sur Chorus Pro » explique les trois gestes (télécharger le Factur-X, ouvrir
  Chorus Pro, déposer) et marque la facture envoyée une fois fait. Le dépôt automatique viendra plus tard.
- **Enregistrer un paiement** : date, montant, moyen (virement, chèque, espèces, carte, prélèvement), note.
  Paiements partiels permis ; « Reste à payer » calculé ; un paiement se supprime (journal).
- **Relancer** : une fenêtre préremplie (1re relance courtoise, 2e plus ferme avec les pénalités), le PDF
  joint ; l'historique des relances reste sur la facture. Pilao propose la relance dans « À traiter » 7 jours
  puis 21 jours après l'échéance ; il n'envoie jamais rien seul.

### 5.7 La liste

Indicateurs : **À facturer** (brouillons, HT), **À encaisser** (émis non payé, TTC), **En retard**,
**Encaissé ce mois-ci**. Filtres : Brouillons, À encaisser, En retard, Payées, Toutes ; recherche par numéro,
client ou objet. Colonnes : numéro, client, objet, date, échéance, TTC, reste à payer, état.
« Nouvelle facture » (libre). « Exporter » : Excel de la liste, et **export comptable** d'une période (une
ligne par facture et par taux de TVA, plus les encaissements), en Excel et en CSV.

## 6. Ce qui change ailleurs

- **Profil** → nouvel onglet **« Facturation »** : mentions légales (§3), IBAN, délai de paiement (30 jours par
  défaut), pénalités (« trois fois le taux d'intérêt légal » par défaut), régime de TVA, TVA sur les débits,
  majoration des produits (%), médiateur, préfixe et prochain numéro, texte libre en bas de facture.
- **Contrat** : « Facturer en début / en fin de période », n° d'engagement et code service (acheteur public),
  carte « Factures » (dernières factures, reste à encaisser), indicateurs de la liste (en cours, récurrent par
  an, passages du mois faits / prévus, en retard) et colonne « Passages AAAA : faits / prévus ».
- **Devis** : « Facturer » sur un devis accepté (§5.1) ; « Copier » (nouveau brouillon, même lignes, client au
  choix) ; dans la liste, marge moyenne pondérée et taux de réussite ; « valable jusqu'au … (dans n jours) » ;
  mention du médiateur sur un devis à un particulier.
- **Chantier** : carte « Factures » (convenu, déjà facturé, reste), « Facturer » (devis ou temps passé), barre
  « Budget consommé » (coût réel sur coût prévu au devis).
- **Produits** (Équipe) : prix de vente facultatif.
- **Clients** : filtres Entreprises, Particuliers, Acheteurs publics, Avec contrat ; colonnes « Contrat »,
  « Facturé sur 12 mois », « À encaisser » ; n° de TVA ; carte « Factures » sur la fiche.
- **Planning** : vue **Mois** (un carré par jour, le nombre de passages et les agents en couleur), en plus
  d'Aujourd'hui et Semaine.
- **Tableau de bord du CRM** : ligne d'indicateurs (À facturer, À encaisser dont en retard, Encaissé ce mois,
  CA de l'année avec l'écart à la même date l'an dernier) ; « À traiter » gagne « Facture prête à émettre »,
  « Facture en retard : relancer », « Chantier terminé : reste à facturer » ; carte « Chantiers en cours »
  avec la barre de budget consommé.

## 7. Statistiques (`/crm/statistiques`)

Année au choix. Tout en HT, pour le gérant seulement.

- **L'année en quatre chiffres** : CA facturé (factures émises moins avoirs, par date d'émission), coût réel
  (heures pointées × coût horaire + produits), marge réelle, encaissé.
- **CA par mois** (barres : contrats, devis et chantiers, factures libres).
- **D'où vient l'argent** : par source et les 10 premiers clients.
- **Rentabilité** par contrat et par chantier : vendu, facturé, coût réel, marge, marge % (tri par colonne,
  clic → la fiche). Réutilise le calcul du lot 2 (« — » sans heure pointée).
- **Heures par agent** : heures, jours travaillés, coût.
- **Devis** : taux de réussite, délai moyen de décision, gagnés et perdus (montants), marge moyenne.
- **Contrats** : récurrent par an et par mois, passages faits sur prévus.
- « Tout exporter vers Excel ».

## 8. Heures pour la paie (Équipe → onglet « Heures »)

- Mois au choix. Par agent : heures totales, dont **nuit** (21 h – 6 h), **dimanche**, **jours fériés**, jours
  travaillés, et le coût (pour le gérant). Lues dans les pointages (heure d'arrivée et de départ, heure de
  Paris) ; un pointage corrigé est marqué ; un passage sans départ est signalé « à corriger », jamais compté.
- Détail par agent : une ligne par passage (jour, client, arrivée, départ, durée).
- « Exporter pour la paie » : Excel (une feuille de totaux, une de détail). Pilao ne calcule ni salaire ni
  majoration en euros : les plages de nuit sont celles de la convention de la propreté, à confirmer.

## 9. Données (nouvelles tables, toutes avec `org_id`)

- `crm_invoices` : genre (contrat, devis, chantier, libre, avoir), état, année, numéro, préfixe, client,
  adresse d'intervention, contrat / devis / chantier / facture annulée liés, période, dates (émission,
  prestation, échéance), lignes (JSON : libellé, unité, quantité, prix HT, taux de TVA, origine), totaux (HT,
  TVA, TTC en centimes), copie des mentions à l'émission (JSON), n° d'engagement, code service,
  autoliquidation, fichier PDF, envoi (date, adresse), annulation.
- `crm_invoice_payments` : facture, date, montant, moyen, note, auteur.
- `crm_invoice_reminders` : facture, date, adresse, niveau.
- `org_billing_settings` (une ligne par entreprise) : les réglages du §6 « Facturation ».
- Colonnes ajoutées : contrat (moment de facturation, n° d'engagement, code service), produit (prix de vente),
  client (n° de TVA).
- Une migration Alembic. Montants en centimes, dates en UTC, affichage à Paris.

## 10. Règles de sécurité et de droit

- Toute requête filtre par `org_id` ; module `crm` exigé ; l'agent n'a aucune route vers les factures.
- Une facture émise est figée : le service refuse toute modification (test dédié) ; seule une suppression de
  brouillon existe ; le journal (`audit_log`) garde émission, envoi, paiement, relance, avoir.
- Aucune facture émise n'est effacée, même client archivé. La suppression d'une entreprise (RGPD) contre la
  conservation de 10 ans : question ouverte (exporter avant de supprimer).
- Le CRM ne consomme pas de crédits (lot 1) : facturer est compris dans le module.

## 11. Hors du lot 3

Raccordement à une plateforme agréée et dépôt automatique sur Chorus Pro (2027, question ouverte), e-reporting
des ventes aux particuliers, paiement en ligne, rapprochement bancaire, avoir partiel, attestation fiscale des
services à la personne, rapport de passage avec photos et signature du client, météo, fil d'activité,
logistique (lot 4).

## 12. Décisions prises par Claude (à revoir si besoin)

1. Approche A (factures dans Pilao, Factur-X, plateforme agréée plus tard).
2. Contrat facturé en fin de période par défaut, brouillon préparé la nuit, jamais émis ni envoyé seul.
3. Numéro donné à l'émission, pas à la création ; correction par avoir total puis copie.
4. Un taux de TVA par ligne (repris du devis ou du contrat), totaux ventilés par taux.
5. Envoi par e-mail depuis Pilao avec le PDF joint, sur clic, « répondre à » l'entreprise.
6. CA des statistiques = factures émises (pas un prix de contrat étalé) ; le récurrent des contrats est montré à part.
7. Heures de nuit 21 h – 6 h, dimanche, jours fériés : séparées, sans montant de paie.
8. Prix de vente d'un produit : le sien, sinon coût + majoration du Profil.

## 13. Tests et réussite

- `pytest` pour chaque route : cas nominal, `module_disabled`, cloisonnement par `org_id`, numérotation sans
  trou sous concurrence, émission refusée sans mention, facture émise non modifiable, prorata d'un contrat
  commencé en cours de mois, acompte + situation + solde = convenu, avoir, paiements partiels, retard.
- Contrôle du fichier : le XML Factur-X est valide (schéma) et ses montants égalent ceux du PDF.
- Front : `vitest` sur les calculs d'affichage ; parcours navigateur : contrat → brouillon → émettre → envoyer
  → paiement → payée ; devis accepté → acompte → solde ; statistiques ; export de paie.
- Réussite : une entreprise facture un mois de contrats et un chantier, encaisse et relance sans quitter
  Pilao, et donne au comptable un fichier qu'il accepte.
