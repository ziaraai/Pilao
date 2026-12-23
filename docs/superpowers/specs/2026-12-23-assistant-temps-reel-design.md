# Assistant vocal : la conversation en temps réel (ElevenLabs)

Demande : « pour koi il est pas comme eleventlabs on en parle realtime », puis « construis le temps réel avec elevenlabs »
(23/12). Annoncé avant l'accord : ElevenLabs écoute et parle, **Pilao répond**, avec les mêmes droits et les mêmes chiffres
vérifiés ; on coupe Pilao en parlant ; environ 0,08 $ la minute ; la clé se colle dans l'administration ; rien n'est
enregistré ; la voix directe (ADR-072) reste le secours. Rien n'est mis en ligne sans un nouvel accord.

## 1. Qui fait quoi

| | ElevenLabs | Pilao |
|---|---|---|
| Écouter, trouver la fin de la phrase, l'écrire | oui | |
| Dire la réponse, se taire quand on parle | oui | |
| Comprendre, chercher, préparer un brouillon, vérifier les chiffres | | oui (`talk.answer`, ADR-069) |
| Droits, journal, budget, brouillons signalés | | oui |

ElevenLabs propose deux branchements : le « Speech Engine » (il ouvre une WebSocket vers notre serveur) et un agent dont le
modèle est **le nôtre** (« custom LLM » : il appelle une adresse web ordinaire, au format Chat Completions). **Retenu : le
second.** Le premier demanderait de changer à la main les réglages nginx de Plesk ; le prix est le même.

## 2. Une conversation

1. La personne touche le micro. La page demande `POST /assistant/live` ; Pilao vérifie le module, le budget du mois et
   l'interrupteur, demande à ElevenLabs un jeton pour une conversation, et **retient à qui est cette conversation**
   (`assistant_calls` : le numéro donné par ElevenLabs → la personne, l'entreprise, la session de connexion).
2. La page ouvre le son (WebRTC) avec ce jeton, qui ne sert qu'une fois. Aucun secret de Pilao n'y passe.
3. À chaque phrase, ElevenLabs appelle `POST /voice/chat/completions` avec deux preuves : **notre clé** (créée par Pilao,
   gardée chiffrée chez nous et comme « secret » chez eux) et le **numéro de la conversation**. Pilao relit alors le compte
   (session ouverte, entreprise non suspendue, module, droit de voir les prix), puis répond comme à l'écrit.
4. La page montre ce qui a été dit et **relit la réponse chez Pilao** (`GET /assistant/live/{id}`) : le texte exact, les
   cartes, l'écran à ouvrir. Ce qu'ElevenLabs renvoie n'est jamais affiché comme une réponse.
5. Fin : la croix, « Échap », « merci », 20 secondes sans personne, page quittée, 15 minutes. La durée va dans `ai_calls`.

## 3. Ce qui se passe quand on parle par-dessus

- **Pilao parle, on le coupe** : ElevenLabs se tait et écoute. La réponse reste écrite.
- **Pilao cherche encore, on ajoute quelque chose** : la recherche s'arrête avant le prochain outil, et la question complétée
  remplace la première dans le journal. Un outil déjà passé reste dans l'histoire : un devis n'est pas fait deux fois.
- **ElevenLabs redemande la même chose** (coupure réseau) : la même réponse, sans rien refaire.
- **Une seule réponse à la fois** par conversation (verrou de la base).

Une recherche de plus de deux secondes : Pilao dit « Je regarde. », une fois. Rien de nouveau n'a été dit (relance d'un
silence) : il se tait. Une panne : il la dit en une phrase, et l'écran la montre.

## 4. Mise en service

Administration, Réglages, « Conversation en temps réel » : la clé ElevenLabs (code de l'application d'authentification
redemandé, jamais réaffichée), puis **« Essayer »** : Pilao crée ou met à jour son agent chez ElevenLabs, ouvre une vraie
conversation, y pose une question d'essai signée, et vérifie que la question revient bien à notre adresse publique avec les
deux preuves, puis qu'une voix répond. L'exploitant l'entend. L'interrupteur ne s'allume qu'après un essai réussi. Éteint au
départ. Une mise à jour de Pilao qui change les réglages de l'agent demande un nouvel essai (la carte le dit).

La voix : la première voix française du compte, sinon la première voix française de conversation de leur bibliothèque.

## 5. Confidentialité

- Réglages de l'agent : aucun enregistrement, conservation de 0 jour, audio et texte effacés, jeton obligatoire.
- L'hébergement en Europe et le mode « aucune conservation » sont réservés à leur offre Enterprise : la voix de la personne et
  ses phrases passent par les États-Unis. ElevenLabs est ajouté à la page « Confidentialité ».
- Jamais envoyés : le nom du compte, son e-mail, l'entreprise (sauf s'ils sont dits, ou dans la réponse à dire).

## 6. Secours

Pas de clé, interrupteur éteint, budget atteint, ElevenLabs injoignable, son bloqué par le réseau : la voix directe prend la
suite dans le même geste. Un micro refusé est dit tel quel. Une conversation coupée en route : une phrase et « Réessayer ».

## 7. Ce qui ne peut pas être vérifié sans une vraie clé

Le naturel de la voix, le délai réel, l'écho sur un téléphone, le format exact de l'en-tête du numéro de conversation :
« Essayer » vérifie ce dernier avant d'allumer quoi que ce soit.
