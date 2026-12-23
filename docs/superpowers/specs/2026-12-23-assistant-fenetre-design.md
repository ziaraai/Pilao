# Assistant, lot 3 (première partie) : la fenêtre écrite

Suite du lot 2 (ADR-069, en ligne le 23/12). Maquette approuvée le 22/12, refaite « presque comme celle de ChatGPT » à la
demande de l'exploitant ; « continue » le 23/12. La voix est la deuxième partie du lot, après le choix du moteur et de son prix.

## 1. But

- **But** : poser une question par écrit depuis n'importe quelle page de l'entreprise, lire la réponse, et voir la bonne
  page s'ouvrir à côté.
- **Réussi quand** : un clic sur la bulle, une phrase, Entrée ; le devis demandé est à l'écran et la conversation reste ouverte
  à côté. Sur téléphone, la fiche s'affiche et la réponse reste lisible.
- **Ce que ce n'est pas** : ni micro ni lecture à voix haute (aucun bouton mort en attendant) ; ni liste des anciennes
  conversations, ni limite, ni trente questions types (lot 4).

## 2. La fenêtre

- **Bulle** en bas à droite, seulement si l'entreprise a le module « Assistant ». Avec le mot « Assistant » sur ordinateur.
- **Grand écran (1 280 px et plus)** : une colonne à droite de la page, qui se resserre. « Agrandir » lui donne toute la page ;
  quand une réponse ouvre un écran, elle reprend sa place à côté.
- **Plus petit** : la conversation prend l'écran (téléphone) ou un volet (tablette). Quand une réponse ouvre un écran, le volet
  se ferme et la réponse reste dans un petit encart au-dessus de la bulle ; un appui rouvre la conversation.
- **Vide** : « Que puis-je faire pour vous ? » et quatre idées selon les modules et le droit « Voit les prix ». Une idée complète
  part aussitôt ; une idée à compléter (« Je veux voir le devis de… ») remplit la barre.
- **Conversation** : la demande dans une bulle grise à droite, la réponse en texte simple à gauche, « Copier ». Entrée envoie,
  Maj + Entrée va à la ligne, Échap ferme. Pendant l'attente : « Je cherche… ».
- **Fiches trouvées** : une ligne chacune, un clic l'ouvre. **Brouillon** : une carte, « Relire » et « Supprimer ».
- **Erreur** : sous la demande, avec « Réessayer » ; la même demande n'est écrite qu'une fois dans le journal.
- La conversation suit d'une page à l'autre et survit à un rechargement (dans cet onglet) ; « Nouvelle conversation » repart de
  zéro ; la déconnexion l'oublie.

## 3. Mes choix, à corriger si besoin

- La maquette montrait « Valider, Modifier, Annuler » sous un brouillon. Dans Pilao, valider c'est envoyer le devis ou émettre la
  facture : cela reste sur leur page, jamais dans la conversation. « Relire » les ouvre. « Annuler » devient « Supprimer », avec
  une confirmation : un devis en brouillon peut donc maintenant être supprimé (`DELETE /crm/quotes/{id}`, brouillon hors dossier
  seulement), comme une facture en brouillon.
- Pas de texte qui s'écrit lettre à lettre : la réponse fait une ou deux phrases.
