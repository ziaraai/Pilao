# 14 — Déploiement

Deux images, construites et vérifiées par la CI à chaque envoi (job `images`) :

| Image | Dockerfile | Contexte | Rôles |
|---|---|---|---|
| `pilao-api` | `apps/api/Dockerfile` | racine du dépôt | API (par défaut), worker, planificateur, migrations |
| `pilao-web` | `apps/web/Dockerfile` | `apps/web` | interface (serveur Next.js autonome) |

L'image `pilao-api` part d'Ubuntu 24.04 : Python 3.12, Tesseract (français) pour l'OCR, LibreOffice 24.2 pour l'export PDF (la version avec laquelle l'export est testé) et les polices Liberation (métriques d'Arial). Elle contient `prompts/` et `schemas/`, lus à l'exécution. Elle tourne sans droits root (utilisateur `pilao`).

## Construire

```bash
docker build -f apps/api/Dockerfile -t pilao-api .
docker build --build-arg NEXT_PUBLIC_API_URL=https://api.example.fr -t pilao-web apps/web
```

L'adresse de l'API est fixée à la construction de l'image web. Derrière un proxy d'entreprise qui inspecte le HTTPS, passer son certificat sans l'écrire dans l'image : `--secret id=extra_ca,src=/chemin/ca.crt`, et `--build-arg HTTPS_PROXY=…` si besoin.

## Lancer

Les services gérés restent hors des images : PostgreSQL 16 avec `pgvector`, Redis et le stockage S3, tous en région UE (question Q7). Exemple complet : `infra/docker-compose.prod.yml`, avec les variables de `infra/production.env.example` à copier dans `infra/production.env` (fichier non versionné).

| Rôle | Commande | Nombre |
|---|---|---|
| migrations | `alembic upgrade head` | une fois par déploiement, avant le reste |
| api | (commande par défaut) uvicorn, port 8000 | 2 ou plus derrière le répartiteur |
| worker | `python -m app.workers.run default default default background` : un mot par ouvrier. Trois pour ce qu'une personne attend, un pour ce que Pilao fait seul (annonces, notes, robot du soir). Il en part moins quand la mémoire manque (1 Go libre par ouvrier en plus), jamais zéro par file ; un ouvrier tué est remplacé (ADR-089) | 1, avec plus de mots si la charge monte |
| worker des gros fichiers | `python -m app.workers.run dce,dce-library` (vérification des DCE envoyés, ouverture des ZIP, copie dans les dossiers, ADR-065 et ADR-067 ; les DCE des entreprises avant ceux de l'administration) | 1 |
| planificateur | `rq cron app/workers/cron.py -u "$REDIS_URL"` | 1 (un second ne gêne pas, ADR-024) |
| web | (commande par défaut) `node server.js`, port 3000 | 2 ou plus |
| antivirus | ClamAV (`StreamMaxLength 260M`, `MaxScanTime 240000` : un DCE de 177 Mo demande plus de 30 s) | 1 |

Le TLS se termine au répartiteur de charge de l'hébergeur ou à un proxy inverse. L'API lit `X-Forwarded-*` (`--proxy-headers`).

## Garde-fous

- **L'API refuse de démarrer en production** avec des réglages de développement : adresse web non `https://`, base de données de développement, stockage S3 local ou sans clés, antivirus ou modèle d'embeddings absent. Le message liste ce qui manque.
- `GET /health` indique que le processus répond ; `GET /ready` indique que la base et Redis répondent (503 sinon), pour le répartiteur de charge.
- Les journaux de l'application sortent sur la sortie standard (`LOG_LEVEL`, `INFO` par défaut).
- LiteLLM utilise sa grille de prix embarquée (`LITELLM_LOCAL_MODEL_COST_MAP=True`) : aucun téléchargement au démarrage.
- Les appels via OpenRouter écartent les fournisseurs d'IA qui conservent les requêtes (`LLM_DENY_DATA_COLLECTION`) ; `LLM_ZERO_DATA_RETENTION=true` n'accepte que ceux qui ne gardent rien du tout.
- **La vitesse** (ADR-089) : l'API compresse elle-même ses réponses JSON, nginx n'a rien à régler ; le journal du worker dit au démarrage combien d'ouvriers sont partis et la mémoire libre (`4 workers: … (6200 MB free)`), et `deploy.sh` recopie cette ligne dans le journal du déploiement.
- Chaque heure, la tâche planifiée efface les tentatives de connexion de plus de 30 jours, les sessions terminées et les liens utilisés ou expirés.
- En production, les e-mails restent bloqués tant qu'aucun fournisseur n'est branché (question Q11) : l'inscription est refusée et les alertes ne partent pas.

## Serveur Plesk du pilote : app.pilao.pro (ADR-033)

Comme pour Ziara : **un envoi sur la branche par défaut de GitHub, une fois la CI verte, est le déploiement.** Le travail se fait dans Claude Code, et aucun accès au serveur n'est nécessaire au quotidien. La clé SSH reste dans les secrets de GitHub.

### Ce qui tourne sur le serveur

Tout est dans `/opt/pilao`, en dehors des dossiers web de Plesk. Le workflow le remplit à chaque déploiement, à partir de `infra/server/` :

| Fichier | Rôle |
|---|---|
| `docker-compose.yml` | PostgreSQL 16 + pgvector, Redis, ClamAV, l'API, le worker, le planificateur, l'interface. Seules l'API (port 8100) et l'interface (port 3100) sont publiées, et seulement sur `127.0.0.1` : c'est nginx (Plesk) qui les sert au monde. |
| `app.env` | Les réglages **sans secret** (versionnés) : adresses, modèles d'IA, envoi d'e-mails. Changer une valeur et pousser suffit. |
| `secrets.env` | **Sur le serveur uniquement.** Il est créé au premier déploiement avec un mot de passe de base de données et une clé de signature tirés au hasard. La clé OpenRouter et le mot de passe SMTP y sont recopiés à chaque déploiement depuis les secrets GitHub. |
| `deploy.sh` | Lancé par le workflow. Il télécharge les nouvelles images (en redemandant si GitHub ne les sert pas encore), vérifie que la file de travail (Redis) répond, migre la base, démarre la nouvelle version, et vérifie que l'API et l'interface répondent. Un fichier de Redis abîmé est réparé après une copie (`damaged-…` dans le volume `redisdata`) ; toute autre panne de Redis est dite, et rien n'est changé. Si la nouvelle version ne répond pas, il **remet la dernière version qui a répondu** (`release.deployed.env`), avec le `docker-compose.yml` qui allait avec (`docker-compose.deployed.yml`). |
| `pilao.sh` | `docker compose` avec les images en service : `./pilao.sh ps`, `./pilao.sh logs -f api worker`. |
| `backup.sh` | Sauvegarde de la base, des fichiers et de `secrets.env`, gardée 14 jours. |
| `nginx-plesk.conf` | Le bloc à coller dans Plesk. |

Les fichiers déposés sont stockés sur le disque du serveur, dans le volume `pilao_files` (`STORAGE_BACKEND=disk`). Les liens de téléchargement sont signés par l'API, valables 5 minutes, et ne peuvent pas être modifiés.

### Mise en place (une fois, dans cet ordre)

1. **Vérifier le serveur** (Plesk > Tools & Settings > SSH Terminal, ou une session SSH root) :
   - la région du VPS doit être **dans l'Union européenne** (Contabo Allemagne : la politique de confidentialité s'y engage) ;
   - il faut environ **3 Go de mémoire libre** (`free -h`) : ClamAV seul en prend environ 1,5 Go ;
   - les ports 8100 et 3100 doivent être libres (`ss -ltn | grep -E ':(8100|3100) '` ne doit rien afficher).
2. **Docker** : installer l'extension Docker (Plesk > Extensions > Docker), puis vérifier `docker compose version`. Si la commande manque : `apt-get install -y docker-compose-plugin`.
3. **Clé de déploiement.**
   - Si ce serveur est celui de Ziara (213.199.44.12), la même clé convient.
   - Sinon, dans le SSH Terminal de Plesk :
     ```bash
     ssh-keygen -t ed25519 -N "" -C pilao-deploy -f /root/.ssh/pilao_deploy
     cat /root/.ssh/pilao_deploy.pub >> /root/.ssh/authorized_keys
     cat /root/.ssh/pilao_deploy        # à copier entièrement, lignes BEGIN et END comprises
     rm /root/.ssh/pilao_deploy         # une fois la clé enregistrée dans GitHub
     ```
4. **Secrets GitHub** (`github.com/ziaraai/Pilao` > Settings > Secrets and variables > Actions > New repository secret) :
   - `PILAO_SSH_KEY` : la clé privée entière ;
   - `PILAO_OPENROUTER_API_KEY` : la clé OpenRouter (de préférence une nouvelle clé réservée au serveur). Depuis le lot 5, elle se remplace aussi dans l'admin (« Réglages ») : la clé de l'admin passe avant, celle de GitHub reste la clé de secours. De même, les modèles d'IA, les imports, le budget d'IA et les adresses d'`app.env` sont les valeurs du serveur, que l'admin peut remplacer ;
   - `PILAO_SMTP_PASSWORD` : le mot de passe de la boîte de l'étape 5.
5. **Boîte d'envoi** : Plesk > Mail > Create Email Address `noreply@pilao.pro`, avec un mot de passe fort. Les e-mails partent par le serveur de messagerie de Plesk (`app.env` : `SMTP_HOST=host.docker.internal`).
   - Si Plesk gère le DNS de `pilao.pro`, activer **DKIM** et vérifier **SPF** (Mail Settings), sinon les messages risquent de finir en indésirables.
   - Plus simple depuis l'ADR-091 : Administration > Réglages > « Envoi des e-mails (SMTP) » change de serveur sans déploiement, essaie avec un vrai e-mail et dit pourquoi un envoi échoue. Ce réglage passe avant `app.env`, qui reste le secours.
   - Pour un fournisseur (Brevo…), changer `SMTP_HOST`, `SMTP_USER` et `SMTP_VERIFY_TLS=true` dans `app.env`.
6. **nginx** : Plesk > Websites & Domains > app.pilao.pro > Apache & nginx Settings.
   - Décocher **Proxy mode**.
   - Coller `infra/server/nginx-plesk.conf` dans **Additional nginx directives**, puis OK. Une erreur rouge veut dire : s'arrêter, rien n'a été changé.
7. **Certificat** : SSL/TLS Certificates > Let's Encrypt pour `app.pilao.pro`, avec la redirection HTTP vers HTTPS.
8. **Premier déploiement** : GitHub > Actions > **Deploy** > Run workflow. Il doit finir en vert par « https://app.pilao.pro answers ». Ensuite, chaque envoi sur la branche par défaut, une fois la CI verte, redéploie tout seul.
9. **Vérifier les e-mails** (SSH Terminal) : `/opt/pilao/pilao.sh exec api python -m app.cli send-test-email vous@exemple.fr`.
   - « Envoyé à … » : c'est bon (regarder aussi les indésirables).
   - « Échec » : la dernière ligne au-dessus dit pourquoi.
     - `Connection refused` ou `timed out` : le port 587 n'est pas ouvert. Plesk > Tools & Settings > Mail Server Settings > cocher **Enable SMTP service on port 587 on all IP addresses**, puis vérifier que le pare-feu laisse passer le port 587.
     - `Authentication failed` / `535` : la boîte `noreply@pilao.pro` n'existe pas, ou son mot de passe n'est pas celui du secret `PILAO_SMTP_PASSWORD`. Le corriger d'un côté ou de l'autre, puis relancer GitHub > Actions > Deploy (le secret n'est recopié qu'au déploiement).
     - `Relay access denied` / `Sender address rejected` : l'adresse d'envoi doit être la boîte elle-même (`SMTP_FROM` dans `app.env`).
   - Une inscription faite pendant la panne n'est pas perdue : le compte existe. Une fois les e-mails réparés, se connecter avec l'adresse et le mot de passe, puis « Renvoyer l'e-mail de confirmation ».
10. **Annonces** : TED et BOAMP sont importés toutes les 2 heures par le service `scheduler` (ADR-036). Pour une passe tout de suite : `/opt/pilao/pilao.sh exec api python -m app.cli import-tenders` (ou `--source ted` / `--source boamp`). Pour vérifier une source sans rien enregistrer : ajouter `--essai` (avec `--limit 50`, le résumé par famille d'avis montre ce qui est lu). Pour compléter les annonces déjà en base après une amélioration d'un lecteur : ajouter `--relire`. Chaque passe est notée dans la table `tender_imports` (lus, créés, erreur).
11. **Sauvegarde nocturne** : Plesk > Tools & Settings > Scheduled Tasks > Add Task.
    - Commande : `/opt/pilao/backup.sh >> /var/log/pilao-backup.log 2>&1`.
    - Fréquence : tous les jours à 03:15, utilisateur root.
    - Les sauvegardes vont dans `/var/backups/pilao`. **Copier aussi ce dossier hors du serveur** (Plesk Backup Manager vers un stockage distant) : une sauvegarde qui reste sur le même disque ne protège pas d'une panne du serveur.
12. **Sauvegarder `secrets.env`** dans un gestionnaire de mots de passe : sans lui, la base sauvegardée ne s'ouvre plus.
13. **Accès super admin** (ADR-040) : dans le terminal (Plesk > Tools & Settings > SSH Terminal) :
    `/opt/pilao/pilao.sh exec api python -m app.cli admin-access vous@exemple.fr --name "Votre nom"`.
    Ouvrez dans les 30 minutes le lien affiché, choisissez un mot de passe (12 caractères au moins), scannez le QR code avec une application d'authentification (Google Authenticator ou équivalent), saisissez son code, puis notez les 8 codes de secours. L'administration est ensuite sur `https://app.pilao.pro/admin`.
    - Téléphone changé ou perdu : un code de secours remplace une fois le code à 6 chiffres. Sans code de secours, relancez la même commande : l'accès est réinitialisé (mot de passe, application, codes, sessions) et un nouveau lien s'affiche.
    - Fermer un compte tout de suite : la même commande avec `--disable`.
    - Changer `APP_SECRET_KEY` rend les secrets des applications d'authentification illisibles : relancez alors la commande pour chaque super admin.
14. **Adresse de contact** (lot 2) : `SUPPORT_EMAIL=contact@votre-domaine.fr` dans `secrets.env`, puis redémarrer. Elle s'affiche dans « Contactez Pilao : … » (entreprise suspendue) et à la fin des e-mails de suppression envoyés au nom de Pilao. Sans elle, le message dit seulement « Contactez Pilao. »
15. **Adresse e-mail des DCE** (ADR-055) :
    - Plesk > Mail > Create Email Address `dce@pilao.pro`, mot de passe fort (noté dans le gestionnaire de mots de passe), taille de boîte 1 Go au moins. Ne rien y lire à la main : Pilao efface chaque message qu'il a lu.
    - Administration Pilao > Réglages > « Adresse e-mail des DCE » : coller le mot de passe et le code de l'application d'authentification, « Essayer la boîte et enregistrer » (Pilao se connecte avant de le garder). Puis « Tester la connexion », et cocher **Active**.
      - « Serveur de messagerie injoignable » : le port IMAP 993 doit accepter les connexions venant des conteneurs (Plesk > Tools & Settings > Firewall, comme pour le port 587).
      - « Connexion refusée » : l'adresse ou le mot de passe ne correspond pas à la boîte de Plesk.
    - Essayer l'adresse d'une entreprise (Profil > « Adresse e-mail des DCE ») : envoyer depuis sa propre boîte un e-mail avec un PDF à `dce+code@pilao.pro`. Il apparaît en 2 minutes dans « À classer » (ou dans le dossier reconnu).
      - Si l'e-mail revient en erreur (« User unknown ») : le serveur de Plesk refuse les adresses avec `+`. Plesk > Mail > Mail Settings > `pilao.pro` > **Mail to nonexistent user : Forward to address** `dce@pilao.pro`. Pilao lit le code dans le destinataire ; les messages pour personne sont effacés.
      - En attendant, un utilisateur peut aussi transférer à `dce@pilao.pro` depuis l'adresse avec laquelle il se connecte à Pilao (rangé « À classer » si son domaine est vérifié par le serveur : DKIM, SPF ou DMARC).
    - Un message que Pilao n'a pas pu lire reste dans la boîte, marqué d'un drapeau (« Tester la connexion » les compte). Le relire après correction : l'enregistrer en `.eml` sur le serveur, puis `/opt/pilao/pilao.sh exec -T api python -m app.cli receive-dce-mail - < message.eml`.

### Au quotidien

- Changer le code ici, puis pousser : la CI vérifie tout (tests, images), puis le workflow **Deploy** met en ligne. L'onglet Actions de GitHub montre chaque déploiement.
- Si la nouvelle version ne répond pas, la précédente est remise toute seule et le workflow finit en rouge. Le message dit quoi regarder.
- Deux envois rapprochés : la CI du premier est annulée, et seul le dernier commit est mis en ligne (un Deploy plus ancien s'arrête avec la note « newer than … »). Une version plus ancienne ne remplace donc jamais une plus récente.
- Si le miroir de paquets d'Ubuntu bloque dans la CI (vu les 5 et 6 novembre 2026), l'installation de Tesseract et LibreOffice abandonne au bout de quelques minutes avec un avertissement. Leurs tests sont alors sautés dans le job `api`, mais le job `images` vérifie l'OCR et chaque conversion LibreOffice dans l'image de production : le déploiement n'est plus bloqué.
- Les migrations de base passent avant la nouvelle version. Elles n'ajoutent que des tables et des colonnes, donc la version précédente fonctionne encore avec la base migrée.
- Lire les journaux : `/opt/pilao/pilao.sh logs --tail 100 api worker`.
- Les avis des testeurs, les coûts de l'IA, les imports et les tâches en erreur : l'administration, `https://app.pilao.pro/admin` (lecture seule). En ligne de commande : `/opt/pilao/pilao.sh exec api python -m app.cli feedback-report --days 7`.

### Restaurer une sauvegarde

```bash
cd /opt/pilao && ./pilao.sh stop api worker worker-dce scheduler web
./pilao.sh exec -T postgres pg_restore -U pilao -d pilao --clean --if-exists < /var/backups/pilao/base-AAAA-MM-JJ.dump
docker run --rm -v pilao_files:/data -v /var/backups/pilao:/backup alpine:3.20 \
  sh -c 'cd /data && tar xzf /backup/fichiers-AAAA-MM-JJ.tgz && chown "$(stat -c %u:%g "$(ls -d ./* | head -n 1)")" .'
./pilao.sh start api worker worker-dce scheduler web
```

Les fichiers de « Tous les DCE » (dossier `library/`, ADR-063) ne sont **pas** dans la sauvegarde : des pièces publiques, volumineuses, que l'on reprend au besoin (14 copies rempliraient le disque). Après une restauration sur un autre serveur, remettre ces annonces dans la liste :
`./pilao.sh exec -T postgres psql -U pilao -d pilao -c "delete from tender_dces where status = 'done'"`.

### Tous les DCE (ADR-063)

- Le robot s'arrête quand la bibliothèque atteint 20 Go (`DCE_LIBRARY_MAX_BYTES`) ou quand il reste moins de 5 Go sur le disque du serveur (`DCE_LIBRARY_MIN_FREE_BYTES`) ; la page le dit et propose « Libérer la place ». Compter environ 12 Mo par DCE de nettoyage, bien plus en BTP (plans).
- Un DCE est envoyé en morceaux de 2 Mo puis vérifié par `worker-dce`, un worker à part qui ne fait jamais attendre les analyses (ADR-065) : la limite de nginx (260 Mo par envoi) ne le concerne plus. Les morceaux attendent dans `uploads/`, hors de la sauvegarde ; ceux d'un envoi abandonné partent après 24 heures.
- Le déploiement vérifie qu'un morceau de 2 Mo traverse nginx jusqu'à l'API (réponse 401 attendue, sans session). S'il échoue avec 403 ou 406 : le pare-feu applicatif de Plesk (ModSecurity) bloque les morceaux ; dans Plesk, domaine `app.pilao.pro`, « Pare-feu d'applications web », le couper pour ce domaine ou retirer la règle notée dans son journal. Avec 413 : `client_max_body_size` manque dans le bloc nginx.
- Les DCE gardés avant l'ADR-067 sont des ZIP fermés : `open_dces_job` (toutes les 5 minutes, sur `worker-dce`) les ouvre et range leurs fichiers, jusqu'à ce qu'il n'en reste aucun. En attendant, ils se téléchargent et se donnent comme avant.
- ClamAV accepte 1 100 Mo et 14 minutes par fichier (`infra/server/docker-compose.yml`). Pendant la vérification d'un gros DCE, compter jusqu'à 2,5 Go de mémoire pour lui seul.
- La collecte part chaque soir à 20 h 10 UTC par le service `scheduler`, le nettoyage à 2 h 27 UTC.

### Le programme pour Windows (ADR-105)

- `.github/workflows/dce-desk.yml` travaille quand `tools/dce-desk/` change : tests sur un vrai Windows avec Edge, un seul `Pilao-DCE.exe` (PyInstaller), ouvert une fois pour vérifier. Depuis la branche par défaut, il remplace le fichier de la version GitHub `pilao-dce`, celui du bouton « Télécharger le programme ». Le dépôt GitHub doit rester public pour que ce lien marche ; sinon, servir le fichier depuis le serveur.
- Une nouvelle version : changer `VERSION` (`pilao_dce/__init__.py`) et `version` (`pyproject.toml`). L'exploitant retélécharge le fichier ; la clé et les réglages restent sur son PC (`%LOCALAPPDATA%\Pilao DCE`).
- Un souci chez l'exploitant : `journal.txt` dans ce même dossier (sans la clé), et `_page.html` dans le dossier de l'annonce quand aucun fichier n'a été reconnu.

### Robot de récupération des DCE (ADR-045)

- L'image de l'API, du worker et du planificateur contient Chromium (sa version sans écran, dans `/opt/pw-browsers`, ≈ 300 Mo de plus) ; le job `images` de la CI vérifie qu'il démarre.
- Le worker doit pouvoir joindre en HTTPS les plateformes des acheteurs (`www.marches-publics.gouv.fr`, `marches.maximilien.fr`…) : pas de pare-feu sortant qui les bloque.
- `DCE_ROBOT_ALLOW_PRIVATE_HOSTS` et `COMPANY_MAIL_ALLOW_PRIVATE_HOSTS` restent faux (le serveur refuse de démarrer sinon).
- Premier contrôle après la mise en ligne : dans un dossier d'essai, coller le lien d'une consultation PLACE ouverte, « Récupérer le DCE » en anonyme, vérifier les pièces, puis supprimer le dossier. En cas de souci avec une plateforme : Admin › Réglages › « Robot de récupération des DCE » coupé (le mode guidé reste).

### Conversation en temps réel (ADR-073)

Rien à changer sur le serveur ni dans nginx (Pilao demande lui-même une réponse sans tampon). Une fois :

1. Un compte payant sur elevenlabs.io, ouvert avec l'adresse e-mail de l'entreprise (leur accord de traitement des données s'applique alors) ; y couper l'entraînement : « Terms and Privacy », « Data use », « Improve the models for everyone ».
2. « Developers », « API Keys » : une clé avec l'accès en écriture aux agents (« ElevenAgents ») et aux voix, et « User » en lecture : le solde s'affiche alors dans « Coûts de l'IA » et « Réglages ».
3. `/admin`, « Réglages », « Conversation en temps réel » : coller la clé, le code de l'application d'authentification, choisir la langue et la voix (« Écouter et choisir une voix »), puis « Essayer la conversation », écouter, et allumer. La carte dit ensuite si la dernière conversation s'est ouverte, et sinon pourquoi. Jamais la clé dans une discussion, ni dans GitHub.

Si l'essai dit qu'ElevenLabs n'a pas obtenu de réponse de Pilao, le pare-feu web de Plesk (ModSecurity) arrête sans doute ses questions : l'étape « ElevenLabs can ask its questions to the API » du dernier déploiement le dit aussi.

### LiveKit, le second choix (ADR-094)

Le service `voice` est déjà lancé par le déploiement ; il ne fait rien tant que LiveKit n'est pas réglé, et il n'ouvre aucun port (il appelle LiveKit). Une fois la conversation avec ElevenLabs essayée :

1. Un compte sur cloud.livekit.io et un projet (l'offre gratuite suffit pour essayer ; choisir une région en Europe si elle est proposée). « Settings », « API keys », « Create key » : l'adresse (`wss://….livekit.cloud`), la clé et le secret.
2. La clé ElevenLabs doit aussi avoir l'accès à « Text to Speech » et « Speech to Text » : l'essai le dit sinon.
3. `/admin`, « Réglages », « LiveKit (second choix) » : coller les trois valeurs et le code, « Essayer LiveKit », écouter, puis « Passer par LiveKit ». Jamais le secret dans une discussion, ni dans GitHub.

Si l'essai dit que le service de voix ne s'est pas relié : `./pilao.sh logs --tail 50 voice`. Pour revenir à ElevenLabs : décocher la case.

### Les demandes de clients (ADR-095)

Fermées au public au départ. Pour essayer : `/admin`, l'entreprise, « Demandes de clients » (et « CRM ») activés ; son métier dans le Profil, ses cadences, son taux horaire et sa liste de prix remplis ; puis `/admin/demandes`, « Copier » l'adresse d'essai, et écrire une demande comme un client. Le devis préparé arrive en une ou deux minutes, dans « Demandes » du CRM. N'ouvrir à tout le monde qu'après l'avis du juriste (Q33, Q34).

## Avant d'ouvrir aux clients

- [ ] Compléter `apps/web/lib/legal.ts` (éditeur, hébergeur, e-mails, sauvegardes, prix, plafond de responsabilité, tribunal). Les pages légales affichent `[À COMPLÉTER : …]` pour tout ce qui manque, et `missingFacts()` en donne la liste.
- [ ] Faire relire les quatre pages par un juriste (mentions, confidentialité, CGU, accord de traitement), et y écrire les garanties du transfert vers OpenRouter (États-Unis) (Q16).
- [ ] Chaque changement de texte : nouvelle version `TERMS_VERSION`, la même dans `apps/api/app/core/legal.py` et `apps/web/lib/legal.ts` (un test le vérifie).
- [ ] Sauvegardes quotidiennes chiffrées chez l'hébergeur, avec une restauration testée, et leur durée de conservation écrite dans la politique de confidentialité (Q15).
- [ ] Laisser `LLM_DENY_DATA_COLLECTION=true` : la politique de confidentialité s'y engage.
- [ ] Renseigner `FEEDBACK_EMAIL` (boîte de l'équipe) pour lire les avis des testeurs le jour même ; `python -m app.cli feedback-report --csv retours.csv` les liste aussi, avec le temps gagné par entreprise.

## Vérifier une image

Le parcours navigateur (`apps/web/e2e`) passe aussi contre les images. Les conteneurs API, worker et web tournent alors en réseau hôte, avec les variables du parcours. Les journaux de l'API sont redirigés vers `api.log`, où le parcours lit le lien de confirmation d'e-mail.
