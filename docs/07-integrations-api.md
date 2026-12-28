# 07 — Intégrations et API externes

Légende : **Vérifié** = confirmé sur la documentation officielle (novembre 2026). **À vérifier** = à confirmer par un appel réel ou la documentation avant de coder ; mettre ce fichier à jour ensuite.

## Synthèse

| API | Usage | Accès | Statut |
|---|---|---|---|
| BOAMP (DILA, Opendatasoft) | Annonces françaises | Gratuit, Licence Ouverte | Vérifié depuis le serveur (2026-11-08), importé toutes les 2 h |
| TED (UE) | Annonces au-dessus des seuils européens | Gratuit, recherche sans clé | Vérifié sur de vrais appels (2026-11-08), importé toutes les 2 h |
| Recherche d'entreprises (data.gouv) | Profil à partir du SIRET | Ouvert, 7 appels/s | Vérifié sur une vraie réponse (2026-11-08) |
| DECP (ministère de l'Économie) | « Qui a gagné avant » : marchés signés | Gratuit, Licence Ouverte 2.0, recherche sans clé | Vérifié sur de vrais appels (2026-12-27), interrogé à la demande |
| APProch (data.gouv) | Achats prévus de l'État (V2) | Fichiers CSV/JSON ouverts | Vérifié |
| API Entreprise (État) | Attestations URSSAF, DGFiP… | **Réservée aux acteurs publics** — inutilisable par Pilao | Vérifié |
| Profils acheteurs (PLACE, Maximilien…) | Téléchargement des DCE | Pas d'API publique connue, souvent compte requis | V2, plateforme par plateforme |

---

## 1. BOAMP

- **Ce que c'est** : avis d'appel public à la concurrence et résultats de marchés, plus avis de PPP et de concessions.
- **Fréquence** : diffusion le jour de publication, 2 fois par jour, 7 jours sur 7 (selon la fiche data.gouv).
- **Accès** : dataset `boamp` sur `https://boamp-datadila.opendatasoft.com`. Licence Ouverte. Pas de clé mentionnée.
- **API** (standard Opendatasoft Explore v2.1) :
  - Schéma du dataset : `GET {BOAMP_API_URL}/catalog/datasets/boamp`
  - Enregistrements : `GET {BOAMP_API_URL}/catalog/datasets/boamp/records?where=...&order_by=...&limit=100&offset=0`
  - Export complet : `GET {BOAMP_API_URL}/catalog/datasets/boamp/exports/json?where=...`
- **Historique et schémas XML** : `https://echanges.dila.gouv.fr/OPENDATA/BOAMP/`
- **Lecteur** : `apps/api/app/integrations/boamp.py` (un jour de parution après l'autre, pages de 100 : `/records` s'arrête à 10 000 ; conversion au format commun, tolérante). Import activé sur le serveur le 2026-11-08 (`BOAMP_IMPORT_ENABLED=true` dans `infra/server/app.env`), désactivé par défaut ailleurs.
- **Lu depuis le serveur le 2026-11-08** (`import-tenders --source boamp --essai`), l'hôte ne répondant pas depuis la session de développement. Champs réels du jeu de données : `idweb`, `id`, `contractfolderid`, `objet`, `filename`, `famille`, `famille_libelle`, `code_departement`, `code_departement_prestation`, `dateparution`, `datefindiffusion`, `datelimitereponse`, `nomacheteur`, `titulaire`, `perimetre`, `type_procedure`, `soustype_procedure`, `procedure_libelle`, `procedure_categorise`, `nature` (ex. `APPEL_OFFRE`), `sousnature`, `nature_libelle` (« Avis de marché »), `sousnature_libelle`, `nature_categorise` (`appeloffre/standard`), `nature_categorise_libelle`, `criteres`, `marche_public_simplifie`, `marche_public_simplifie_label`, `etat` (`INITIAL`), `descripteur_code`, `dc`, `descripteur_libelle` (thésaurus BOAMP, pas des CPV), `type_marche` (liste : `FOURNITURES`, `SERVICES`, `TRAVAUX`), `type_marche_facette`, `type_avis`, `annonce_lie`, `annonces_anterieures`, `source_schema`, `gestion`, `donnees`, `url_avis`.
  - `donnees` est l'avis complet en JSON ; pour un avis européen, au format eForms (`{"EFORMS": {"ContractNotice": …}}`). Les codes CPV y sont lus (`cbc:ItemClassificationCode`) : vérifié sur 3 avis réels (39000000, 50532400…).
  - Le lieu d'exécution est dans `code_departement_prestation`, le département de l'acheteur dans `code_departement`.
  - `datelimitereponse` est l'instant exact en temps universel (« 2026-11-30T11:00:00+00:00 » = « 12:00:00+01:00 » dans `donnees`) : gardé tel quel, affiché en heure de Paris. Vérifié sur 3 avis le 2026-11-08.
  - La Corse est écrite `20A` / `20B` (Pilao et les profils : `2A` / `2B`, converti) ; `code_departement_prestation` était vide sur les 3 avis vus.
- **Lecture en deux temps** (BOAMP publie plus de mille avis par jour, de 20 à 80 Ko chacun avec `donnees`) : pour chaque jour de parution, une liste légère (`select=idweb,datelimitereponse,nature,nature_libelle`), puis l'avis complet seulement pour ceux encore ouverts, pas encore en base et qui ne sont pas des attributions (`where=idweb = "…" OR …`, 40 par requête). Relire deux jours toutes les 2 heures ne retélécharge donc rien.
- **Ce que Pilao lit dans `donnees`** (`apps/api/app/integrations/boamp_donnees.py`) : la description, le montant estimé, les lots et le lien du dossier de consultation. Avis européens (eForms) : chemins exacts (`cac:ProcurementProject/cbc:Description`, `…/cac:RequestedTenderTotal/cbc:EstimatedOverallContractAmount`, `cac:ProcurementProjectLot`, `…/cac:CallForTendersDocumentReference/…/cbc:URI`, sinon `cbc:BuyerProfileURI`). Avis nationaux : par les noms de champs (texte le plus long d'un champ « description » ou « objet », premier « montant » ou « valeur », premier lien « doc », « consult » ou « dce », sinon « profil » ou « acheteur ») ; leur forme réelle se vérifie avec `import-tenders --source boamp --essai --limit 50`, qui donne par famille le nombre d'avis avec description, montant et lien.
- **Contrôle sur 300 avis réels** (2026-11-08, `--essai --since 2026-11-05 --limit 300`) : JOUE 187 avis (description 187, montant 81, lien du dossier 187) ; FNS 96 (88, 26, 82) ; MAPA 16 (16, 0, 14) ; DSP 1 (1, 0, 1). Les montants manquent quand l'acheteur ne les publie pas. Des liens contiennent `&amp;` : décodés.
- **Première passe sur le serveur** (2026-11-08, 14 jours) : 3 427 avis ouverts lus en entier, 3 396 nouveaux, 28 rectificatifs appliqués à leur avis d'origine (le lien `annonce_lie` fonctionne), en 5 minutes environ.
- **Vérification depuis le serveur** : `/opt/pilao/pilao.sh exec api python -m app.cli import-tenders --source boamp --essai` affiche la vraie liste des champs, les clés d'un vrai avis, le début de `donnees` et 3 avis tels que Pilao les lit, sans rien enregistrer. Corriger `boamp.py` d'après ce résultat, enregistrer un exemple dans `apps/api/tests/fixtures/boamp_record.json`, puis passer `BOAMP_IMPORT_ENABLED=true` dans `infra/server/app.env`.
- **Points ouverts** : quotas Opendatasoft (anonyme), lien du DCE / profil acheteur dans `donnees`, volume par jour (BOAMP ne se filtre pas par CPV côté serveur : tous les avis de la période sont lus, le pré-filtre de chaque entreprise trie).
- **Stratégie d'import** : celle de TED (ci-dessous) : depuis la dernière passe réussie moins un jour, upsert sur `(source='boamp', source_id=idweb)`.

## 2. TED (Tenders Electronic Daily)

- **Endpoint** (vérifié) : `POST https://api.ted.europa.eu/v3/notices/search`, sans clé.
- **Vérifié sur de vrais appels le 2026-11-08** (lecteur `apps/api/app/integrations/ted.py`, exemples réels dans `apps/api/tests/fixtures/ted_notices.json`) :
  - requête : `place-of-performance IN (FRA) AND classification-cpv IN (90910000 …) AND publication-date >= 20261101`. **La recherche par CPV est hiérarchique** : 90910000 ramène aussi 90911200, 90911300, etc. (même total que la liste détaillée) ;
  - un champ inconnu est refusé avec la liste complète des champs acceptés (1 830) ;
  - pagination : `paginationMode: "ITERATION"`, 250 avis par page au plus, `iterationNextToken` jusqu'à `null` ;
  - types d'avis : `cn-standard` (appel à concurrence), `can-standard` et `can-modif` (attribution) ; une procédure garde son `procedure-identifier` d'un avis à l'autre ; un avis de modification porte `change-notice-version-identifier` (= identifiant de l'avis d'origine + version) et `change-description`, et **répète l'avis entier** ;
  - champs utilisés : `title-proc`, `description-proc`, `buyer-name`, `buyer-identifier` (parfois un SIRET, parfois un numéro interne), `buyer-post-code`, `place-of-performance` (NUTS), `place-of-performance-post-code-lot` / `-proc`, `classification-cpv`, `contract-nature-main-proc`, `procedure-type`, `estimated-value-proc` / `-cur-proc` / `-lot`, `deadline-receipt-tender-date-lot` + `-time-lot`, `identifier-lot`, `title-lot`, `document-url-lot`, `links.html.FRA` ;
  - textes par langue (`{"fra": …}`, `{"mul": […]}`) ; dates avec un décalage parfois faux (« 2026-11-30+02:00 ») : une date limite française est lue en heure de Paris ; liens avec `&amp;`.
- **Correspondance** : une annonce Pilao par procédure (`source_id = procedure-identifier`) ; chaque avis de modification est un rectificatif sous son propre numéro de publication ; une attribution est gardée sous son numéro (V2) ; le département vient du code postal du lieu d'exécution, sinon de l'acheteur.
- **Mesure** (2026-11-08) : 14 jours d'avis France pour les CPV des métiers = 132 avis lus en 3 s.

## 3. API Recherche d'entreprises

- **Base URL** (vérifié) : `https://recherche-entreprises.api.gouv.fr`
- **Accès** (vérifié) : ouvert, limite de **7 appels par seconde** (peut être abaissée en cas de surcharge).
- **Recherche** (vérifiée le 2026-11-08) : `GET /search?q={siret}&page=1&per_page=1` → `results[0]` avec `siren`, `nom_complet` (avec le sigle : « ENG-PRO (E.P.) »), `nom_raison_sociale`, `nature_juridique`, `activite_principale`, `tranche_effectif_salarie`, `etat_administratif`, `dirigeants[]` (`nom`, `prenoms`, `qualite`, `type_dirigeant`), `siege` et `matching_etablissements[]` (`siret`, `adresse`, `numero_voie`, `indice_repetition`, `type_voie`, `libelle_voie`, `complement_adresse`, `code_postal`, `libelle_commune`, `departement` — absent pour les établissements secondaires).
- **Pièges vus sur la vraie réponse** : `adresse` contient déjà le code postal et la ville (la rue est reconstruite à partir de ses parties) ; un dirigeant peut figurer deux fois (« SAOUD » / « SAOUD (SAOUD) », prénoms avec ou sans trait d'union).
- **Usage** : US-1.1 (pré-remplissage). Mettre en cache 24 h, gérer le 429 avec un délai.
- **Implémentation** : `apps/api/app/integrations/recherche_entreprises.py` (3 tentatives, attente exponentielle, `Retry-After` respecté, cache 24 h en mémoire). Endpoint public `GET /companies/lookup?siret=` (limité à 20 appels/min/IP) ; à l'inscription, l'identité de l'organisation est complétée côté serveur, sans jamais bloquer si l'API est en panne. La fixture `tests/fixtures/recherche_entreprises_sample.json` garde la structure de la vraie réponse, avec des valeurs fictives.

## 4. « Qui a gagné avant » : marchés signés et avis d'attribution (ADR-096) — vérifié le 2026-12-27

**Marchés signés (DECP)**, publiés par le ministère de l'Économie :
- **Base URL** : `https://data.economie.gouv.fr/api/explore/v2.1` (`DECP_API_URL`), même moteur qu'au BOAMP, sans clé, Licence Ouverte 2.0.
- **Deux jeux, à lire tous les deux** : `decp-2022-marches-valides` (763 877 lignes) et `decp-v3-marches-valides` (702 901 lignes), `GET /catalog/datasets/{jeu}/records?where=…&order_by=datenotification desc&limit=100`.
- **Recherche** : `startswith(acheteur_id,"{SIREN}") and (startswith(codecpv,"909") or search(objet,"nettoyage"))`. L'acheteur est connu par son SIRET, jamais par son nom.
- **Pièges** : pas de nom de titulaire (`titulaire_id_1` : le nom vient de l'API Recherche d'entreprises) ; un SIRET peut avoir perdu ses premiers zéros ; `NC`, `CDL`, `MQ NC` veulent dire « rien » ; un montant sous 500 € est une valeur de remplissage ou un prix unitaire ; pour un accord-cadre, le montant est un maximum ; les avenants sont dans `montantmodification` et `dureemoismodification`.
- **Implémentation** : `app/integrations/decp.py` (plusieurs tentatives : des connexions sont coupées).

**Avis d'attribution du BOAMP** : même API qu'au §1, `nature = "ATTRIBUTION"`, cherchés par le nom de l'acheteur ou son SIRET, et des mots de l'objet (`app/integrations/boamp_awards.py`). Trois formes : l'ancien formulaire européen (jusqu'en 2023), eForms, et le texte des formulaires nationaux, montré tel quel. Le titulaire est donné dans 91 à 94 % des avis de 2021 à 2023, 1 % en 2024, 86 à 88 % en 2025 et 2026.

**Le numéro de l'acheteur** : dans l'avis BOAMP (`CODE_IDENT_NATIONAL`, ou l'organisation eForms), sinon dans ses derniers avis, sinon `GET /search?q={nom}&departement=…` de l'API Recherche d'entreprises, accepté seulement sans doute possible (`app/domain/public_buyer.py`). Une entreprise dont l'annuaire cache le nom (`[NON-DIFFUSIBLE]`) est montrée par son SIRET.

**Mesure** : 100 annonces de nettoyage ouvertes, acheteur reconnu 100 fois, marché d'avant trouvé 79 fois, environ 2 s par recherche.

## 5. APProch — Projets d'achats publics (V2)

- Achats prévus par l'État avant publication de l'AO.
- `https://www.data.gouv.fr/datasets/projets-dachats-publics` (CSV et JSON, Licence Ouverte 2.0).

## 6. Attestations : ce qui n'est PAS possible

- **API Entreprise** : réservée aux acteurs publics ; les éditeurs privés ne peuvent l'utiliser que pour le compte d'un client public, et sans accès aux données. → **Pas d'utilisation par Pilao.**
- **URSSAF** : l'attestation de vigilance se télécharge depuis l'espace en ligne de l'entreprise ; elle est valable 6 mois et son authenticité peut être vérifiée sur urssaf.fr.
- **INPI** : attestation d'immatriculation au RNE gratuite sur `https://data.inpi.fr/`, avec SIRET permettant de vérifier l'authenticité.
- **Assurances** : pas d'API ; dépôt du PDF.
- Piste V2 : partenariat avec une plateforme de conformité fournisseurs (ex. Aprovall Portal, ex-e-attestations) — pas d'API publique documentée à ce jour.

## 7. OpenRouter (hors LiteLLM) — vérifié le 2026-11-12

Les appels d'IA passent par LiteLLM (`app/ai/llm.py`). L'administration (lot 5, ADR-044) lit en plus, par `app/ai/openrouter.py` (adresse `OPENROUTER_API_URL`, `https://openrouter.ai/api/v1`) :
- `GET /models` (public) : `data[]` avec `id`, `name`, `pricing.prompt` et `pricing.completion` (dollars par jeton, en texte ; `"-1"` pour le routeur `openrouter/auto`), `context_length`, `supported_parameters` (`response_format` = réponse JSON), `architecture.input_modalities` (`image`). 432 modèles le 2026-11-12, dont 369 avec `response_format`.
- `GET /key` avec `Authorization: Bearer <clé>` : 200 et `data.usage`, `data.limit`… ; 401 pour une clé refusée. Sert à vérifier une clé avant de l'enregistrer.
- `GET /credits` avec la clé : `data.total_credits` et `data.total_usage`, en dollars (le crédit du compte).

**La voix de l'assistant** (ADR-071, `app/ai/speech.py` ; LiteLLM ne sait pas le faire avec OpenRouter). Formats lus dans la bibliothèque officielle le 2026-12-23, **à vérifier au premier vrai essai** (« Essayer la voix » dans l'administration le fait) :
- `POST /audio/transcriptions` : `{model, input_audio: {data (base64), format}, language, response_format: "json", provider}` → `{text, usage: {cost}}`, le coût en dollars.
- `POST /audio/speech` : `{model, input, voice, response_format: "mp3", provider}` → le son, sans le coût (calculé : `VOICE_SPEAK_USD_PER_MILLION_CHARS`).
- `GET /audio/transcriptions/models` et `GET /audio/speech/models` : les modèles ; pour la voix, `data[].endpoints[].output_modalities[]` donne les noms de voix quand le fournisseur les déclare.
- Prix relevés le 2026-12-23 : environ 0,004 $ la minute écoutée et 13 $ le million de signes lus (Voxtral, de Mistral). Voix françaises de Voxtral 3 : Marie (`voice_592`), Manon, Léa, Camille ; pas de voix d'homme en français parmi les voix prêtes.
- `provider.data_collection: "deny"` est envoyé aussi : si aucun fournisseur ne l'accepte, l'essai échoue et la voix reste éteinte.

**La recherche sur Internet** (ADR-088, `app/ai/web_search.py`). Formats lus dans la bibliothèque officielle le 2026-12-25, **à vérifier au premier vrai essai** (« Essayer la recherche » dans l'administration le fait) :
- `POST /chat/completions` avec `tools: [{type: "openrouter:web_search", parameters}]` : OpenRouter fait la recherche et rend la réponse finale, sans tour de plus. Paramètres envoyés : `engine: "exa"` (aussi `auto`, `native`, `firecrawl`, `parallel`, `perplexity`), `max_results`, `max_uses`, `max_characters`, `user_location` (France).
- Les pages sont dans `choices[0].message.annotations[]` : `{type: "url_citation", url_citation: {url, title}}`.
- Le prix est dans `usage.cost` (dollars, tout compris) ; à défaut, `usage.server_tool_use_details.web_search_requests` × `WEB_SEARCH_USD`. Prix d'Exa relevé dans des sources qui ne disent pas la même chose : 0,005 à 0,007 $ par recherche, plus la lecture par le modèle.

## 7 bis. ElevenLabs — la conversation en temps réel (ADR-073)

Formats lus dans leurs bibliothèques officielles (Python et `@elevenlabs/client` 1.44.1) le 2026-12-23, **à vérifier au premier vrai essai** (« Essayer la conversation » le fait de bout en bout). Tout passe par `app/ai/realtime.py`, en-tête `xi-api-key`, adresse `ELEVENLABS_API_URL`.
- Réglages de l'agent et adresses comparés à leur description publique (`api.elevenlabs.io/openapi.json`) le 23/12/2026 : conformes. Leurs conditions (`elevenlabs.io/agents-terms`, 3.5) demandent de dire avant de parler que c'est une IA et que la voix passe par ElevenLabs : c'est écrit sous la barre de l'assistant.
- `GET /v1/convai/agents` : vérifie la clé et son accès aux agents. `GET /v1/voices` puis `GET /v1/shared-voices` et `POST /v1/voices/add/{…}/{…}` : la voix. La carte de l'administration montre celles du compte (jamais une voix clonée) puis la bibliothèque (`language`, `gender`, `search`, `sort=trending`, `include_custom_rates=false`, 20 par page) ; une voix de la bibliothèque est ajoutée au compte à l'essai (ADR-076). Les extraits (`preview_url`) sont lus par le navigateur de l'exploitant.
- `GET /v1/user/subscription` (lu dans leur documentation le 24/12/2026) : le solde montré dans l'administration (`character_limit` moins `character_count`, ce sont leurs « crédits »), `next_character_count_reset_unix`, `current_overage`, `has_open_invoices`. La clé doit avoir l'accès « User » en lecture (`user_read`) ; sans lui, la carte dit comment le donner et le reste marche. Les crédits achetés à l'avance (« Pay As You Go ») ne sont pas décrits dans cette réponse : à vérifier sur un vrai compte.
- Réglages de la voix : `tts.speed` de 0,7 à 1,2, `turn.turn_eagerness` (`patient`, `normal`, `eager`), `agent.language`.
- `POST /v1/convai/secrets` : notre clé, gardée chez eux comme secret ; `POST /v1/convai/agents/create` : l'agent (`llm: custom-llm`, sans modèle de secours, sans enregistrement) ; `PATCH` des deux à l'essai suivant.
- `GET /v1/convai/conversation/token` (WebRTC, le navigateur) et `/get-signed-url` (WebSocket : l'essai, et le second chemin du navigateur quand un réseau bloque le premier), avec `include_conversation_id=true` : une entrée, pour une conversation, et son numéro.
- **Leur appel chez nous** : `POST {API_PUBLIC_URL}/voice/chat/completions` ([custom LLM](https://elevenlabs.io/docs/eleven-agents/customization/llm/custom-llm)), `Authorization: Bearer <notre clé>` et l'en-tête `x-pilao-conversation` (variable `system__conversation_id`) ; réponse en `text/event-stream`. Outils système `end_call` et `skip_turn` rendus en `tool_calls`.
- Prix : [0,08 $ la minute](https://elevenlabs.io/pricing/api). Vie privée : [réglages de l'agent](https://elevenlabs.io/docs/eleven-agents/customization/privacy) ; [hébergement en Europe](https://elevenlabs.io/docs/overview/administration/data-residency) avec l'offre Enterprise ; [entraînement des modèles](https://elevenlabs.io/privacy-policy) à couper dans le compte (« Terms and Privacy », « Data use »).

## 7 ter. LiveKit — le second choix de la conversation (ADR-094)

Lu dans leurs bibliothèques officielles (`livekit-agents` et `livekit-client` 2.26.3) et essayé avec leur serveur libre v1.14.1 le 2026-12-26 ; **LiveKit Cloud à vérifier au premier essai** (« Essayer LiveKit »).
- Vérifier les clés : `POST {adresse}/twirp/livekit.RoomService/ListRooms`, avec un jeton signé par le secret.
- Une conversation : un jeton avec la salle, ses réglages (fermée après 30 s sans personne, 5 s après le départ de la page) et l'appel du service `pilao` ; la page entre, le service aussi.
- Dans la salle : `lk.agent.state` (écoute, réfléchit, parle), `lk.transcription` (ce qui a été entendu et dit).
- L'oreille et la voix sont celles d'ElevenLabs, en direct : `wss://…/v1/speech-to-text/realtime` et `/v1/text-to-speech/{voix}/multi-stream-input`.
- Leur bibliothèque n'écoute rien pendant les 3 premières secondes de la voix, par peur d'un écho : coupé (`aec_warmup_duration`), sinon ce qu'on dit à ce moment est perdu. Le navigateur enlève l'écho.
- Prix publics lus le 26/12/2026, **à vérifier sur la première facture** : offre gratuite de 5 000 minutes de participants par mois (2 par minute de conversation), puis 0,0005 $ la minute.

## 8. Plateformes des acheteurs (DCE) — vérifié le 2026-11-13

Essai réel depuis GitHub (ADR-045), 250 avis TED récents :

| Plateforme | Avis | Retrait sans compte | Robot de Pilao |
|---|---|---|---|
| PLACE + Atexo régionales (Maximilien, Mégalis, Ternum, AMPA…) | 55 | oui, sans captcha ; robots.txt `Disallow:` vide | **oui** (ZIP de 11 et 12 Mo obtenus) |
| AWS (`marches-publics.info`, `aws-achat.info`) | 65 | oui, mais code captcha (et hCaptcha) | non : récupération guidée |
| achatpublic | 31 | robots.txt `Disallow: /`, hCaptcha | non |
| e-marchespublics | 24 | accès anonyme derrière un captcha | non |
| marches-securises | 25 | non testé : les avis ne donnent que l'accueil, et le site (une application) lit ses données sur un autre serveur, `wsp.atline.fr` ; pas de vrai `robots.txt` (vu le 2026-12-22) | non |

**Sites à captcha, avec le programme pour Windows** (ADR-105, vus le 2026-12-28) :
- **AWS** (`www.marches-publics.info`) : pas de robots.txt (404). Page `…fuseaction=dematEnt.login&type=DCE&IDM=<n>` : un captcha pour s'identifier, et le lien « retirer le DCE en mode anonyme » vers `dce.avertissement`, où se trouve le code à taper (`#texteCaptcha`, puis « RETRAIT ANONYME », formulaire vers `dce.cnxAnonyme`). Un marché en lots passe ensuite par `dce.verifLotsDCE`. **À vérifier** : la page des fichiers après le code, jamais vue d'ici. **Limite de débit** : le site a fermé l'accès au programme de l'ADR-105 le 2026-12-28, à la 22e annonce (`/entreprises-comptebloque.htm`, « page d'opposition AWS » : « robot d'aspiration » au-delà des « limites imposées par notre charte éditoriale », contact `support-entreprises@aws-france.com`). Ne pas y retourner par programme avant leur réponse (Q35).
- **e-marchespublics** (`www.e-marchespublics.com`) : robots.txt n'interdit rien. Page de la consultation, onglet « DOSSIER » (caché au départ), lien `a.dce-anonymous`, puis le captcha de Google (reCAPTCHA) envoyé à `/dce/captcha`. **À vérifier** : ce qui suit.
- **achatpublic** : robots.txt `Disallow: /`, le programme n'y clique sur rien.

**Sites Atexo ajoutés le 2026-12-22** (ADR-063) : robots.txt `Disallow:` vide, pas de captcha, et un vrai DCE récupéré anonymement par le robot sur chacun : `marchespublics596280.fr`, Nantes Métropole, Ville de Marseille, Aix-Marseille-Provence Métropole, Bouches-du-Rhône, Solaere (Recia), Local Trust, La Réunion, Adullact, Pays de la Loire, eGuadeloupe, Ain, Eure, Inrap. Pas ajoutés : Montpellier (`marches.montpellier3m.fr`, aucune consultation ouverte), `marches-publics.finances.rie.gouv.fr` (ne répond pas), et ceux pas encore ouverts depuis l'environnement (Meuse, Vienne, hôpitaux de `marches-publics-hopitaux.com`).

**Recherche d'une consultation par sa référence** : `/?page=Entreprise.EntrepriseAdvancedSearch&searchAnnCons&keyWord=<référence>`, sans compte. Chaque résultat est un `.item_consultation` : numéro (`…refCons`), code de l'acheteur (`…orgCons`), référence puis intitulé (`.objet-line .small`), objet complet (`…panelBlocObjet`). La ponctuation d'une référence change parfois entre l'avis et le site (« 2026/035 », « 2026-035 »). Une référence BOAMP « PPP1ZD-87/6199/2026-10-CC » porte un préfixe du formulaire : le site ne connaît que « 2026-10-CC ». Deux acheteurs donnent parfois la même référence (« 202607 ») : l'intitulé ou l'objet les départage.

Parcours Atexo : `…/entreprise/consultation/<n>?orgAcronyme=<code>` (taille « Dossier de consultation - 10,56 Mo », date limite) → `index.php?page=Entreprise.EntrepriseDemandeTelechargementDce&id=<n>&orgAcronyme=<code>` → choix `…$choixAnonyme` ou `…$choixTelechargement` (+ `nom`, `prenom`, `email`, `raisonSocial`, `etablissementEntreprise`, `siren`, `siret`), case `…$accepterConditions`, (sur certains sites, comme l'Ain, la case ne paraît qu'avec l'identification), « Valider » → « Télécharger le Dossier de consultation » (`…completeDownload`). Close ou réservée : « L'accès à cette consultation n'est pas autorisé ». **À vérifier au premier vrai usage** : le sens du champ `siret` (le robot y met les 5 derniers chiffres quand il en attend 5) et le mode identifié.

## Règles techniques communes

- Client HTTP unique (`httpx`) avec timeouts, 3 tentatives avec attente exponentielle, journalisation des erreurs.
- Respecter les limites de débit ; sur les profils acheteurs, seulement le robot de l'ADR-045 (PLACE et Atexo, à la demande, une page toutes les 10 s par site, robots.txt, jamais de captcha).
- Conserver la réponse brute (`tenders.raw`) pour pouvoir re-parser sans rappeler l'API.
