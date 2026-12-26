# LiveKit, second choix pour la conversation en temps réel (SUI-4)

Demande (26/12) : garder ElevenLabs et ajouter LiveKit « comme second choix, pour essayer » ; « si LiveKit échoue, on
revient à ElevenLabs ». LiveKit Cloud d'abord, puis LiveKit sur notre serveur : même code, autre adresse, autres clés.
Rien n'est mis en ligne sans un nouvel accord.

## 1. Qui fait quoi

| | ElevenLabs (aujourd'hui) | LiveKit |
|---|---|---|
| Transporter le son entre la page et le serveur | ElevenLabs | LiveKit (une « salle » par conversation) |
| Entendre et écrire les phrases | leur agent | Pilao, avec Scribe d'ElevenLabs |
| Trouver la fin de la phrase, se taire quand on parle | leur agent | Pilao (bibliothèque LiveKit Agents, sur notre serveur) |
| Dire la réponse | leur agent | Pilao, avec la même voix ElevenLabs |
| Répondre | Pilao, `POST /voice/chat/completions` | **la même adresse**, mêmes droits, mêmes chiffres vérifiés |

Nouveau : un **service de voix** (`python -m app.workers.voice`) qui se relie à LiveKit et entre dans chaque salle. Il dort
tant que LiveKit n'est pas réglé. Il relit les réglages toutes les quelques secondes : aucune variable à poser sur le serveur.

## 2. Une conversation

1. `POST /assistant/live` : si LiveKit est choisi, essayé, et que le service de voix a donné signe de vie, la page reçoit
   l'adresse de LiveKit et un jeton pour **une** salle, valable deux minutes pour entrer, micro seulement. Sinon : ElevenLabs.
2. La page entre dans la salle, le service aussi. À chaque phrase, il demande la réponse à Pilao avec la clé de Pilao et le
   numéro de la salle. La table `assistant_calls` dit à qui elle est, comme pour ElevenLabs.
3. L'écran relit la réponse chez Pilao, comme aujourd'hui. À la fin, la salle est fermée.

## 3. Quand LiveKit échoue

| Panne | Ce qui se passe |
|---|---|
| Service de voix arrêté, LiveKit injoignable | ElevenLabs dès le départ, sans attente |
| La salle ne s'ouvre pas en 8 secondes | ElevenLabs, dans le même geste ; LiveKit n'est plus essayé sur cette page pendant 5 minutes |
| Coupure en pleine conversation | la même conversation reprend avec ElevenLabs : en 3 secondes si le service s'arrête proprement (une mise à jour), en une dizaine s'il est tué en pleine phrase |
| ElevenLabs échoue aussi | la voix de secours (ADR-071), comme aujourd'hui |

L'administration garde la dernière conversation passée par LiveKit et la raison d'un échec.

## 4. Administration

Carte « Conversation en temps réel » : partie « LiveKit (second choix) ». Adresse du projet, clé, secret (code de
l'application d'authentification redemandé, secret chiffré, jamais réaffiché), vérifiés auprès de LiveKit avant d'être gardés.
« Essayer LiveKit » tient une vraie conversation d'une phrase : la salle, le service, la réponse de Pilao, la voix, puis
l'oreille (la phrase dite est réécrite par ElevenLabs et comparée). Le choix « LiveKit » ne s'ouvre qu'après un essai réussi.
Une autre clé ElevenLabs ou LiveKit : essai à refaire, retour à ElevenLabs.

La voix, la langue, la vitesse et la réactivité sont celles déjà choisies pour ElevenLabs.

## 5. Coût et vie privée

- Environ 0,03 $ la minute au lieu de 0,08 $ (Scribe 0,39 $ l'heure, voix rapide 0,05 $ les 1 000 caractères, LiveKit deux
  participants à 0,0005 $). L'offre gratuite de LiveKit Cloud compte 5 000 minutes de participants par mois : 2 500 minutes
  de conversation. Prix lus le 26/12/2026 dans leurs pages publiques, à confirmer sur la première facture.
- LiveKit (États-Unis) devient un sous-traitant tant que ce choix est actif. Il transporte le son, ne l'enregistre pas ; ni
  nom, ni e-mail, ni entreprise ne lui sont donnés.
- **Limite** : hors de leur agent, ElevenLabs peut garder dans l'historique du compte ce qui est dit, des deux côtés (l'option « aucune
  conservation » est réservée à leur offre Enterprise). La carte le dit. À n'activer que pour l'essai tant que ce n'est pas réglé.

## 6. Écarté

- Les modèles de LiveKit (« Inference ») : une facture et un sous-traitant de plus, et ElevenLabs n'y est plus.
- Un agent hébergé chez LiveKit : payé à la minute, et le code de Pilao chez eux.
- Une salle ouverte par notre propre code, sans leur bibliothèque : la fin de phrase et les coupures de parole à réécrire.
