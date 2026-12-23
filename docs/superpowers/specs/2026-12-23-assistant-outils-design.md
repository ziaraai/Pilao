# Assistant vocal, lot 2 : les outils, les brouillons, le journal, la question écrite

Deuxième des quatre lots (maquette et plan approuvés le 22/12, « continue le travail sur l'assistant vocal » le 23/12).
Ce lot est le cerveau et les mains de l'assistant, côté serveur. La fenêtre et la voix sont le lot 3.

## 1. But, et ce que ce n'est pas

- **But** : à partir d'une demande en français, Pilao retrouve la bonne fiche, dit l'essentiel avec les vrais chiffres,
  donne l'adresse de l'écran à ouvrir, et prépare un devis ou une facture **en brouillon**.
- **Réussi quand** : les trois demandes du cahier des charges aboutissent (« je veux voir le devis Dupont », « écris-moi le
  devis pour Martin », « fais la facture du chantier Dupont ») ; un compte sans les prix n'en obtient aucun, quoi qu'il
  demande ; rien n'est envoyé, émis, signé ou supprimé.
- **Ce que ce n'est pas** : ni la bulle, ni la voix (lot 3) ; ni documents (attestation, compte rendu : phase 2 du cahier
  des charges) ; ni limite de minutes, ni écran du journal (lot 4).

## 2. Approches

1. **Des outils côté serveur, les mêmes pour l'écrit et la voix** (retenue). Le modèle choisit un outil et des mots ; Pilao
   fait tout le reste avec ses services existants. Le moteur vocal du lot 3 appellera les mêmes outils avec la session de
   l'utilisateur. Un moteur se remplace sans toucher aux outils.
2. Donner au modèle les adresses de l'API : il voit des identifiants et des centimes, et se trompe. Écartée.
3. Tout faire dans le moteur vocal de Google : rien ne marche sans lui, ni à l'écrit. Écartée.

## 3. Les outils

| Outil | Ce qu'il fait | Il faut |
|---|---|---|
| `find` | une fiche par un nom ou un numéro, quel que soit son type | CRM ou dossiers |
| `list` | une liste filtrée (type, état, mots, dates) : nombre, total, dix lignes | module ; prix pour devis, factures, commandes |
| `read` | l'essentiel d'une fiche | idem |
| `planning` | les passages d'une période, d'une personne | CRM |
| `to_do` | « À traiter » du tableau de bord | CRM |
| `figures` | chiffre d'affaires, marge, encaissé d'une année | CRM et prix |
| `hours` | les heures d'un mois, par personne | CRM |
| `stock` | articles à commander, à compter, ou par leur nom | CRM |
| `price_list` | « Ma liste de prix » | prix |
| `open_page` | un écran de Pilao par son nom | module de l'écran |
| `draft_quote` | un devis en brouillon | CRM et prix |
| `draft_invoice` | une facture en brouillon (chantier, devis accepté, contrat) | CRM et prix |

- **Un outil interdit n'est pas proposé au modèle**, et le serveur le refuse s'il est appelé quand même.
- **Une fiche se désigne par les mots de l'utilisateur** (« Dupont »), ou par la référence courte que Pilao a donnée.
  Une seule fiche correspond : elle s'ouvre. Plusieurs : Pilao rend la liste, rien ne s'ouvre, l'assistant demande laquelle.
  Aucune : Pilao propose les noms proches (« Dupond » pour « Dupont »), sans en ouvrir une seule de lui-même.
- **Le modèle ne reçoit jamais de centimes ni de dates brutes** : « 936,00 € », « mardi 22 décembre 2026 ». Les totaux sont
  comptés par Pilao.

## 4. Les brouillons

- **Devis** : le client, l'objet, les lignes (prestation, quantité). Le prix vient de « Ma liste de prix » ; un prix dicté est
  accepté et signalé (« prix dicté : à vérifier »). Client inconnu, prestation absente de la liste sans prix, quantité
  manquante : **rien n'est créé**, l'assistant demande. TVA 20 % et 30 jours, comme l'écran.
- **Facture** : d'un chantier (heures pointées et produits, comme « Facturer le temps passé »), d'un devis accepté (acompte,
  situation, solde), d'un contrat (la période du jour). Un chantier né d'un devis accepté : l'assistant demande « le devis ou
  le temps passé ? ». Un brouillon existe déjà : il s'ouvre, rien n'est créé en double.
- **Marque** : `by_assistant` sur le devis et la facture, « Brouillon créé par l'assistant » sur leur page tant qu'ils sont
  en brouillon, et dans le journal de l'entreprise.
- **Deux fois la même demande** en deux minutes dans la même conversation ne crée qu'un brouillon.

## 5. La question écrite

`POST /assistant/messages` : la demande, l'écran ouvert (pour « ce chantier »), la conversation. Le modèle répond à chaque
tour par un outil ou par sa réponse (quatre outils au plus). Une ou deux phrases, le détail est à l'écran.
**Garde des chiffres** : un montant ou un pourcentage de la réponse absent des données rendues par Pilao et des mots de
l'utilisateur fait refaire la réponse une fois ; ensuite la phrase est remplacée par « Voici ce que j'ai trouvé. ».

## 6. Le journal

Tables `assistant_conversations` (entreprise, personne, écrit ou voix) et `assistant_entries` (question, outil avec ce qu'il a
rendu, réponse). Une conversation n'est lue que par la personne qui l'a eue. **Effacé après 90 jours** ; la marque des
brouillons et le journal de l'entreprise restent.

## 7. Mes choix, à corriger si besoin

- **Un module « Assistant »**, activé entreprise par entreprise dans l'administration, éteint au départ : on l'essaie avec une
  entreprise avant les autres, et la question « inclus ou en option » reste ouverte.
- Pas de crédits comptés pour l'instant : le budget d'IA mensuel de l'entreprise le borne ; les limites sont le lot 4.
- Le modèle de l'assistant se choisit dans l'admin, tâche « Assistant » ; au départ, celui de la rédaction.
- L'assistant ne crée pas de client : un nom mal entendu ferait un mauvais client. Il ouvre l'écran « Nouveau client ». (Remplacé par l'ADR-077 : il le crée, après une recherche dans le registre.)
