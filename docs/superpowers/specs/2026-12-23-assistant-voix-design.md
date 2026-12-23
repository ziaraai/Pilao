# Assistant vocal, lot 3 (suite) : la voix

Demande : « continue le travail sur la voix de l'assistant » (23/12). Cahier des charges : appuyer pour parler, une onde
pendant l'écoute, la phrase s'écrit, la réponse est lue et écrite, l'écran s'ouvre. La fenêtre existe (ADR-070).

## 1. Le moteur

Le cahier des charges avait choisi Gemini Live de Google. Vérifié le 23/12 (pages officielles lues par recherche, bibliothèques
officielles pour les formats) :

| | Gemini Live | Écouter puis lire, par OpenRouter (Mistral) |
|---|---|---|
| Clé | une nouvelle clé payante Google | celle qui sert déjà à Pilao |
| Conservation | 55 jours chez Google, pour la surveillance des abus | `data_collection: deny`, comme tous nos appels |
| Politique de confidentialité de Pilao | à changer : elle promet un fournisseur qui ne garde rien | inchangée sur ce point |
| Chiffres vérifiés (ADR-069) | non : le modèle parle seul, la garde ne lit pas la voix | oui : la question et la réponse sont du texte |
| Rapidité | répond aussitôt, on peut le couper en parlant | 2 à 4 secondes ; on le coupe en touchant le micro |
| Prix | environ 0,03 $ la minute de conversation | environ 0,004 $ la question (10 s dites, 200 signes lus) |

**Retenu : écouter puis lire.** Même ordre de prix ; ce qui décide, ce sont la conservation, la clé et la garde des chiffres.
Gemini Live reste possible plus tard : `POST /assistant/conversations/{id}/tools` ne change pas.

## 2. Ce que fait la personne

- Un **micro** dans la barre, à côté d'« Envoyer ». Il n'apparaît que si la voix est activée et si l'appareil sait enregistrer.
- Elle touche, elle parle : la barre montre l'onde et le temps, avec « Annuler » et « Envoyer ». 60 secondes au plus, puis envoi.
- Sa phrase s'écrit dans la conversation, l'assistant cherche, la réponse s'écrit **et se lit** (seulement si la question a été
  dite). Toucher le micro ou « Couper la voix » l'arrête.
- « Écouter » sous chaque réponse, à côté de « Copier ».
- Sur téléphone, la réponse pliée en note se lit aussi, avec un micro pour enchaîner.
- **Jamais d'écoute permanente** : fermer la fenêtre, changer d'onglet ou verrouiller le téléphone arrête le micro et jette le son.

Ce qui peut mal tourner, dit en une phrase : micro refusé, aucun micro, rien entendu (rien n'est envoyé), service indisponible
(le son est gardé dans la page : « Réessayer » sans redire).

## 3. Côté serveur

- `app/ai/speech.py` : `listen` (WAV → texte) et `speak` (texte → MP3) par OpenRouter (`/audio/transcriptions`,
  `/audio/speech`), avec la clé et le choix de fournisseurs de tous nos appels, le budget mensuel de l'entreprise, et une ligne
  dans `ai_calls` (`assistant_listen`, `assistant_speak`).
- `GET /assistant/voice` `{available}` ; `POST /assistant/listen` (WAV 16 kHz mono, 60 s au plus, vérifié avant tout envoi) →
  `{text}` ; `POST /assistant/entries/{id}/speech` → le son d'une réponse **de la personne**, jamais un texte libre (sinon la
  route lirait n'importe quoi à nos frais). Un compte qui ne voit plus les prix n'entend pas une ancienne réponse qui en parle.
- Le son n'est **jamais** écrit : ni base, ni fichier, ni journal. La phrase, elle, est dans la conversation (90 jours).
- Un texte à lire est préparé : « 936,00 € HT » se dit « 936 euros hors taxes ».
- Un prix dit en lettres (« quinze euros ») vaut le prix écrit en chiffres pour la garde des chiffres.

## 4. Mise en service

Dans l'administration, Réglages, « Voix de l'assistant » : **« Essayer la voix »** fait dire une phrase française, la fait
réécrire, compare, et garde le premier modèle qui réussit parmi ceux du serveur (`VOICE_LISTEN_MODELS`,
`VOICE_SPEAK_MODELS`). L'exploitant entend la voix et lit la phrase entendue. L'interrupteur ne s'allume qu'après un essai
réussi. Éteint au départ.

## 5. Laissé pour la suite

Voix d'homme ou de femme au choix, limite de minutes par entreprise, parler sans toucher (conversation continue) : lot 4.
