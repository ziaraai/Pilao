# 06 — Modèle de données (PostgreSQL)

Conventions : `id uuid pk default gen_random_uuid()`, `created_at` / `updated_at timestamptz`, montants en **centimes** (`bigint`), toutes les tables métier ont `org_id uuid not null references organizations(id)` (sauf tables globales signalées).

## Comptes

```sql
organizations (
  id, siren char(9) not null, siret char(14) unique not null,
  name text not null, legal_form text, naf_code text,
  address_line text, postal_code text, city text, department char(3),
  headcount_range text, logo_file_id uuid null,
  headcount int null,                          -- l'effectif total dit par l'entreprise (ADR-107), le seul écrit
  brand_color text null,                       -- couleur des titres des documents Word
  phone text, contact_email text,              -- pré-remplissage DC1/DC2 (saisis une fois)
  signatory_name text, signatory_role text,    -- personne habilitée à engager l'entreprise
  suspended_at timestamptz null,               -- suspendue par l'administration (lot 2)
  suspension_reason text null,                 -- raison saisie par Pilao, jamais montrée au client
  modules text[] not null default '{veille,reponse}',  -- modules actifs (lot 3, ADR-041 ; clés de app/modules.py)
  plan_id uuid not null -> plans,              -- sa formule (lot 4) ; à la création : la formule par défaut
  welcome_credits_at timestamptz null,         -- crédits offerts déjà donnés (jamais deux fois)
  created_at, updated_at
)

users (
  id, org_id, email citext unique not null, full_name text,
  role text check (role in ('org_admin','org_member')) not null,
  password_hash text, email_verified_at timestamptz, last_login_at timestamptz,
  sees_prices boolean not null default true  -- « Voit les prix » (ADR-066, migration 0046) ; un org_admin les voit toujours
)

-- Administration de la plateforme (ADR-040) : tables globales, jamais filtrées par org_id
platform_admins (
  id, email citext unique, full_name text, password_hash text,
  totp_secret_enc text,              -- secret de l'application d'authentification, chiffré (core/crypto.py)
  totp_confirmed_at timestamptz,     -- vide tant que l'activation n'est pas finie
  totp_last_step bigint,             -- dernier pas de temps accepté : un code ne sert qu'une fois
  recovery_codes jsonb default '[]', -- empreintes SHA-256 des codes de secours restants
  setup_token_hash char(64) unique, setup_expires_at timestamptz,   -- lien d'activation, 30 min
  last_login_at timestamptz, disabled_at timestamptz,
  desk_key_hash char(64) unique,     -- la clé du programme Windows « Pilao DCE » (ADR-105, migration 0071), jamais la clé
  desk_key_created_at timestamptz, desk_key_used_at timestamptz
)
platform_admin_sessions ( id, admin_id -> platform_admins cascade, token_hash char(64) unique,
                          expires_at, revoked_at, user_agent, ip inet )         -- 12 h
platform_audit_logs ( id, admin_id -> platform_admins set null, admin_email text, action text,
                      org_id uuid null,  -- sans clé étrangère : la ligne survit à l'entreprise
                      at timestamptz, ip inet, meta jsonb )                      -- 12 mois

-- Formules et crédits (lot 4, ADR-043)
platform_settings ( key text pk, value jsonb null, secret text null, secret_last4 text null,
                    updated_at, updated_by -> platform_admins set null )
  -- lot 5 (ADR-044) : une ligne par réglage changé dans l'admin ; pas de ligne = valeur du
  -- serveur. La clé OpenRouter : `secret` chiffré (Fernet, clé dérivée d'APP_SECRET_KEY).

plans ( id, name text (unique, sans la casse), description text, modules text[],
        monthly_credits int, welcome_credits int, price_note text,   -- price_note : pour l'exploitant seul
        is_default bool (une seule à vrai), archived_at timestamptz null, created_at, updated_at )
credit_prices ( action text pk, credits int, updated_at )   -- sans ligne : le prix de départ du registre
credit_entries ( id, org_id, at, kind text check in ('charge','refund','grant','welcome'), action text null,
                 monthly int, extra int,       -- négatifs pour une prise : où elle a été prise
                 month date null,              -- 1er jour du mois de Paris de la prise
                 bid_id -> bids set null, user_id -> users set null, platform_admin_id -> platform_admins set null,
                 reason text null, ref_id uuid null,             -- le travail payé (analyse, mémoire, chapitre…)
                 refund_of uuid unique -> credit_entries )        -- un remboursement, une seule fois
```

## Profil

```sql
company_profiles (                      -- 1 ligne par org
  org_id pk, trades text[],             -- ex. {'nettoyage_locaux','vitrerie'}
  cpv_codes text[], keywords_include text[], keywords_exclude text[],
  departments text[], max_distance_km int null,
  min_amount_cents bigint null, max_amount_cents bigint null,
  revenue_y1_cents bigint, revenue_y2_cents bigint, revenue_y3_cents bigint,
  activity_y1_cents bigint null, activity_y2_cents bigint null, activity_y3_cents bigint null,  -- la part de l'activité (DC2)
  essentials_hidden_at timestamptz null,  -- « Plus tard » sur la carte des 8 informations
  min_score_alert int default 60, completeness_pct int default 0
)

human_resources ( id, org_id, qualification text, count int, description text,
  status text null, crm_qualification text null,    -- le métier de l'Équipe dont la ligne vient (ADR-099)
  counted_apart bool default false )                -- « ce sont d'autres personnes » : plus signalée (ADR-107)
equipment       ( id, org_id, name text, category text, quantity int, spec_file_id uuid null,
  brand, model, noise_db, last_check_on, ownership null check (in ('owned','rented')),
  crm_product_id null -> crm_products )             -- l'article du stock dont la ligne vient
company_people  ( id, org_id, role check (in ('site_manager','deputy','team_leader','other')), name,
  job_title null, years_total null, years_company null, diplomas null, worksites null,
  cv_file_id null -> files, agreed bool default false )  -- sans accord : ni nom, ni CV dans un dossier
company_products ( id, org_id, name, brand null, model null, usage null, standard null,
  sheet_file_id null -> files, sheet_date null, crm_product_id null -> crm_products )
company_facts   ( id, org_id, kind check (in ('commitment','other')), key null, label, value )
-- key : un des cinq engagements habituels (app/domain/essentials.py), une seule fois par entreprise
profile_source_dismissals ( id, org_id, source unique par entreprise )  -- « Ne pas reprendre » : 'product:…', 'contract:…'
certifications  ( id, org_id, name text, number text, valid_until date, file_id uuid null )

company_references (                    -- "references" est un mot réservé SQL
  id, org_id, client_name text, client_type text check (client_type in ('public','private')),
  title text, location text, department char(3), amount_cents bigint,
  year int, duration_months int, description text, cpv_codes text[],
  photo_file_ids uuid[], embedding vector(?),  -- dimension selon le modèle choisi
  surface_m2 int null, sector text null, contact text null,
  citation text null check (in ('yes','no')),  -- le client accepte d'être cité ; 'no' : cité nulle part
  crm_contract_id null -> crm_contracts, crm_project_id null -> crm_projects
)

profile_suggestions (                   -- US-1.6 : lignes proposées depuis les documents
  id, org_id, kind text check (kind in ('human_resource','equipment','certification','reference')),
  data jsonb,                           -- les champs, au format de la saisie du profil
  missing text[],                       -- champs obligatoires encore vides
  document_id uuid references knowledge_documents on delete cascade,
  page smallint null, heading text null, excerpt text,  -- la source : phrase recopiée
  key text,                             -- clé normalisée (doublons)
  status text check (status in ('pending','accepted','dismissed'))
)
-- index (org_id, status) ; la lecture est suivie par jobs (kind = 'profile_prefill', ref_id = org_id)
```

## Base documentaire (RAG)

```sql
knowledge_documents (
  id, org_id, file_id, kind text check (kind in
    ('memoir_template','past_memoir','qse_policy','technical_sheet','other')),
  title text, status text, error text null
)

document_chunks (
  id, org_id, source_type text check (source_type in ('knowledge','dce')),
  source_id uuid,                       -- knowledge_documents.id ou dce_files.id
  page_from int, page_to int, heading text null,
  content text not null, tokens int,
  embedding vector(?), metadata jsonb
)
-- index : ivfflat ou hnsw sur embedding, + index (org_id, source_type)
```

## Annonces (tables globales, sans org_id)

```sql
tenders (
  id, source text check (source in ('boamp','ted')), source_id text,
  unique (source, source_id),
  notice_type text,                     -- contract_notice | correction | award | other
  title text, description text, buyer_name text, buyer_siret text null,
  procedure text, contract_nature text, -- services / travaux / fournitures
  cpv_codes text[], departments text[], nuts_codes text[],
  estimated_amount_cents bigint null, published_at timestamptz,
  deadline_at timestamptz null, notice_url text, documents_url text null,
  buyer_reference text null,            -- la référence du marché chez l'acheteur (ADR-063)
  lots jsonb, raw jsonb not null,
  duplicate_of uuid null references tenders(id),  -- même marché reçu de l'autre source
  corrections jsonb                       -- rectificatifs reçus : [{source_id, received_at, changes}]
)                                         -- index GIN sur cpv_codes et departments

tender_dces (                             -- « Tous les DCE » (admin, ADR-063, migration 0043) : pièces publiques, sans org_id,
                                          -- données à toutes les entreprises (ADR-064)
  id, tender_id unique references tenders(id),
  status text check (status in ('running','draft','done','error','skipped')),  -- draft : des fichiers déposés, pas encore « DCE complet » (ADR-067)
  origin text check (origin in ('robot','manual')) null, outcome text null, message text null,
  site text, source_url text null, attempts smallint, tried_at timestamptz null,
  storage_key text null, sha256 text null,  -- le ZIP gardé fermé avant l'ADR-067 (plus écrits)
  filename text null, size_bytes bigint null, fetched_at timestamptz null,
  exported_at timestamptz null,           -- parti dans un ZIP « Tout télécharger »
  deposited_by uuid null                  -- l'administrateur qui l'a déposé
)

tender_dce_files (                        -- les fichiers de ce DCE, ZIP ouverts (ADR-067, migration 0047) ; publics, sans org_id
  id, tender_dce_id references tender_dces(id) on delete cascade,
  path text,                              -- avec ses dossiers : « Lot 1/CCTP.pdf »
  size_bytes bigint, sha256 text null,
  kind text check (kind in ('rc','cctp','ccap','ae','bpu','dpgf','dqe','annex','plan','other')),
  storage_key text null,                  -- vide : connu par son nom seulement (mot de passe)
  note text null,                         -- ce que la page dit à côté du nom
  to_open bool,                           -- un ZIP gardé fermé avant l'ADR-067 : open_dces_job l'ouvre
  created_at, updated_at
)

dce_uploads (                             -- un DCE envoyé en morceaux (ADR-065, migration 0045), effacé une fois enregistré
  id, org_id null,                        -- vide : dépôt de l'administrateur sur une annonce
  tender_id null references tenders(id), bid_id null references bids(id),  -- un dépôt par fichier d'une annonce, un seul par dossier
  mode text check (mode in ('library','new','add')), auto_analysis bool,
  files jsonb, part_bytes int, received int[],  -- [{name, size, modified}], morceaux reçus : un envoi repris n'envoie que les autres
  status text check (status in ('receiving','checking','error')), error text null,
  user_id uuid null, admin_id uuid null, ip text null, created_at, updated_at
)

tender_matches (                          -- seules les annonces qui passent le pré-filtre
  id, org_id, tender_id, unique (org_id, tender_id),
  reasons jsonb,                          -- pourquoi elle correspond (CPV, mot-clé, département)
  score smallint null check (0..100), explanation text, relevant_lots jsonb, score_error text,
  status text check (status in ('new','tracked','dismissed')) default 'new',
  dismiss_reason text null, bid_id uuid null, model text, prompt_version text,
  scored_at timestamptz, digested_at timestamptz,  -- vue par l'e-mail quotidien
  viewed_at timestamptz null              -- ouverte ou suivie la première fois (ADR-064, migration 0044)
)

tender_past_awards (                      -- « Qui a gagné avant » d'une annonce (ADR-096, migration 0064) : données publiques, sans org_id
  id, tender_id unique references tenders(id) on delete cascade,
  status text check (status in ('searching','ready','error')),
  asked_at timestamptz,                   -- gardé 7 jours ; 1 heure si une liste n'a pas répondu
  question jsonb,                         -- objet, acheteur, codes : changés, la recherche repart
  result jsonb,                           -- {} pendant la recherche ; acheteur reconnu, marchés d'avant, autres marchés, listes sans réponse
  created_at, updated_at
)

bid_answers (                             -- étape « À remplir » : une réponse par question et par dossier (ADR-100, migration 0067)
  id uuid pk, org_id uuid not null, bid_id uuid not null,  -- on delete cascade
  key text not null,                      -- « deputy », « commitment:rework », « marker:… », « line:… », « promise:… » ; unique avec bid_id
  theme text not null, label text not null, value text not null,
  kept boolean,                           -- « Garder pour les prochains dossiers ? » ; null : pas encore répondu
  written jsonb default '{}',             -- {chapitre: nombre de fois} où la réponse a été écrite : ce que « Changer » remplace
  created_at, updated_at
)

profile_reads (                           -- une plaque, une fiche ou un CV lu pour le profil ou le stock (ADR-101, migration 0068)
  id uuid pk, org_id uuid not null,
  kind text check (kind in ('equipment','product','person')),
  status text check (status in ('reading','ready','error')), error text,
  file_id uuid not null,                  -- une photo est effacée avec la lecture ; une fiche ou un CV reste joint à la ligne enregistrée
  photo boolean,                          -- lu sur une photo : tout est à vérifier
  found jsonb,                            -- la ligne proposée et ce qui est à vérifier
  created_by uuid null,                   -- la lecture disparaît quand la ligne est enregistrée ou écartée, et après 7 jours
  created_at, updated_at
)

bid_past_awards (                         -- la même recherche pour un dossier créé sans annonce
  id, org_id, bid_id unique references bids(id) on delete cascade,
  status, asked_at, question, result, created_at, updated_at
)

notifications (                           -- ce qui a déjà été envoyé (aucun e-mail en double)
  id, org_id, kind text,                  -- digest | vault_expiry | correction
  key text, unique (org_id, kind, key),   -- « 2026-11-05 », « <document>:<fin>:30 »…
  recipients smallint, created_at
)
```

## Dossiers de réponse

```sql
bids (
  id, org_id, tender_id uuid null,      -- null si DCE déposé hors veille
  title text, buyer_name text, deadline_at timestamptz,
  document_answers jsonb default '{}',  -- {ligne: réponse} : ce que l'entreprise a répondu pour DC1, DC2, listes et planning (ADR-078, migration 0054)
  facts_sources jsonb,     -- qui a changé la date, l'acheteur ou l'objet en dernier, la page, et la valeur d'avant (ADR-075)
  status text check (status in ('to_review','in_progress','submitted','won','lost','dropped')),
  -- lot_label : le ou les lots auxquels l'entreprise répond, « Tous les lots » (ADR-107)
  lot_label text null, submitted_amount_cents bigint null,
  result_rank int null, result_notes text null, owner_user_id uuid,
  archived_at timestamptz null  -- rangé par l'entreprise, à part du statut (ADR-102, migration 0069)
)

dce_versions (
  id, org_id, bid_id, version int, uploaded_by uuid, status text, diff_summary text null,
  origin text default 'deposit',        -- deposit | retrieval (robot) | update (surveillance), ADR-045
                                          -- | mail (ADR-055) | library (« Tous les DCE », ADR-064)
  source_url text null                  -- le lien d'où le robot l'a récupérée
)

-- Récupération des DCE (migration 0028, ADR-045) : bids.dce_url (lien collé), bids.dce_watch jsonb
-- (taille, date limite, dernière vérification, échecs, interrompue) ; organizations.dce_retrieval_mode
-- (identified | anonymous | null = demander), buyer_contact_first_name / _last_name / _email
dce_fetches (
  id, org_id, bid_id,
  kind text,                            -- retrieval | update | check
  mode text null,                       -- identified | anonymous
  status text,                          -- pending | running | done | error
  outcome text null,                    -- ok, unchanged, changed, closed, unreadable, refused_identity,
                                        -- too_big, captcha, robots, unavailable, disabled, busy
  message text null, site text, size_label text null,
  source_url text null,                 -- le lien de cette tentative (migration 0029) : un lien corrigé repart de zéro
  dce_version_id uuid null, requested_by uuid null, created_at, finished_at
)  -- une seule récupération active par dossier (index unique partiel)

inbound_mails (                         -- adresse e-mail des DCE (ADR-055, migration 0035)
  id, org_id, message_id text,          -- unique par entreprise : un e-mail rangé une fois
  sender text, subject text, received_at,
  kind text,                            -- dce (pièces jointes) | notice (lien, avis de modification)
  status text,                          -- to_sort | filed | ignored
  bid_id uuid null, suggested_bid_id uuid null,
  file_ids uuid[],                      -- pièces gardées en attendant d'être rangées
  attachment_names text[], skipped jsonb, links text[], note text null
)  -- organizations.dce_mail_code : le code de dce+CODE@pilao.pro ; dce_versions.origin 'mail'

dce_files (
  id, org_id, dce_version_id, file_id,
  detected_kind text,                   -- rc, ccap, cctp, ae, bpu, dpgf, dqe, annex, other
  kind_confirmed bool default false,
  page_count int, ocr_used bool, text_status text
)

dce_analyses (
  id, org_id, bid_id, dce_version_id, data jsonb not null,   -- schemas/dce_analysis.schema.json
  go_no_go_score int, model text, prompt_version text, created_at
)

requirements (
  id, org_id, bid_id, dce_analysis_id,
  ref text,                             -- ex. "CCTP-12"
  text text, category text,             -- frequency, surface, product, schedule, staff, quality, safety, environment, other
  source_file_id uuid, page int, importance text   -- mandatory / expected / nice_to_have
)
```

## Mémoire et documents générés

```sql
memoirs (
  id, org_id, bid_id, version int, status text,  -- draft, generating, ready, exported
  outline jsonb, outline_source text check (outline_source in ('rc_imposed','org_template','sector_default')),
  estimated_pages numeric, max_pages int null,
  -- ADR-108, migration 0074
  preparation jsonb null,       -- ce qui est décidé avant d'écrire : {guiding_line, key_messages, avoid, crossings, commitments, chapters, tables}
  review_status text,           -- none, pending, ready, stale (le texte a changé depuis), error
  review_error text null, review jsonb null,  -- {scores, findings} ; une remarque garde sa citation exacte du mémoire
  layout jsonb null             -- {template: bandeau|moderne|sobre|compact, cover, contents, requirements} ; null : proposé par Pilao
)

memoir_sections (
  id, org_id, memoir_id, position int, title text,
  content_md text, criterion_ref text null,     -- sous-critère de notation couvert
  sources jsonb,                                -- [{chunk_id, reference_id, ...}]
  flags jsonb,                                  -- [{type:'to_complete'|'number'|'name'|'commitment'|'length', text, term}]
  generated_by_model text, prompt_version text, edited_by_user bool default false,
  revision int default 0,                       -- version courante ; une modification part de celle-ci
  read_revision int null                        -- « C'est bon » : la version relue par l'entreprise (ADR-106, migration 0072) ; tombe quand le texte change
)

memoir_section_revisions (                      -- US-4.4 CA4 : tout texte qu'a eu un chapitre
  id, org_id, section_id, revision int, unique (section_id, revision),
  origin text check (origin in ('generated','edited','restored')),
  content_md text, flags jsonb, sources jsonb, covered_refs text[],
  instruction text null, model text null, prompt_version text null, created_by uuid null, created_at
)

conformity_items (
  id, org_id, memoir_id, requirement_id, section_id uuid null,
  status text check (status in ('covered','partial','missing')), excerpt text, comment text
)

generated_documents (
  id, org_id, bid_id, memoir_id uuid null,
  kind text,  -- dc1, dc2, staff_list, equipment_list, references_list, planning, commitment, memoir_docx, memoir_pdf, bundle_zip
  dce_file_id uuid null,  -- commitment (ADR-098) : l'acte d'engagement du DCE qui a été rempli
  status text check (status in ('pending','ready','error')), error text,
  file_id uuid null, to_complete jsonb,  -- les [À COMPLÉTER] du document
  warnings jsonb,                        -- avertissements acceptés avant l'export (US-4.6 CA4)
  meta jsonb, created_by uuid, created_at  -- les 3 derniers de chaque type sont gardés par dossier
)
```

## Chiffrage (ADR-049)

```sql
pricing_rates (            -- une ligne par entreprise (Profil)
  id, org_id unique, hourly_rate_cents int null check (> 0),
  night_pct int null, sunday_pct int null, holiday_pct int null,
  labour_cost_cents int null check (> 0)  -- CRM (ADR-058) : coût horaire chargé, pour la marge seulement
)

price_sheets (             -- un fichier de prix (BPU, DPGF, DQE) d'un dossier
  id, org_id, bid_id, dce_file_id unique,
  source_file_id null,     -- le .xlsx rempli : celui de l'acheteur ou sa conversion (.xls, .ods)
  filled_file_id null,     -- la dernière copie remplie remise (remplacée à chaque téléchargement)
  status text check (status in ('reading','ready','error')), error text null,
  lines jsonb,             -- [{id « Feuille!B5 », sheet, section, label, unit, quantity, price_cell, hours_cell, rate_cell, hourly, surcharge}]
  mirrors jsonb,           -- {ligne: [cases du lien rompu]}
  warnings jsonb, notes jsonb,
  entries jsonb,           -- {ligne: {hours | price_cents | service_id}} saisis ou repris de la liste de prix
  rate_cents int null,     -- taux du dossier (sinon celui du profil)
  excluded_sections jsonb, -- consultations (ADR-052) : rubriques mises de côté, ni remplies ni comptées
  mode text default 'grid' check (mode in ('grid','document')),  -- document : PDF ou Word lu page par page, prix rendus dans un DPGF Excel écrit par Pilao (ADR-056)
  included bool default false,  -- lu sans crédit : compris dans la lecture des documents d'une consultation (ADR-056)
  created_by null
)

productivity_rates (       -- « Mes cadences » (ADR-062, migration 0042)
  id, org_id, name, m2_per_hour numeric(9,2) check (> 0), position int
)

analysis_comments (        -- ce que l'entreprise dit d'un point de l'analyse (ADR-068)
  id, org_id, bid_id, dce_analysis_id null, created_by null,
  point,                   -- 'site_visit', 'requirements'… ou 'all' (toute l'analyse)
  item null,               -- l'élément d'une liste : numéro d'exigence, nom de pièce, texte du point
  label, text,
  status,                  -- reading | done | error
  error null,
  verdict null,            -- fixed | company | kept | answered | noted
  answer null, source jsonb null,
  set_aside, wider,        -- ne concerne pas l'entreprise ; touche d'autres points
  proposed jsonb null,     -- « Garder ma version » : ce que le DCE contredit
  change jsonb null,       -- le point avant et après, pour « Annuler »
  subject jsonb null,      -- la ligne telle qu'elle était : retrouvée par son texte à l'analyse suivante (ADR-074, migration 0051)
  confirmed_at null,       -- dernier « Garder ma version » : le DCE de ce jour-là était connu
  follow_up null,          -- ce que la dernière analyse en a fait : carried | conflict | newer | gone | applied | contradicted | not_found | replaced | silent
  created_at, updated_at
)

memoir_comments (          -- ce que l'entreprise demande de changer dans le mémoire (ADR-078, migration 0055)
  id, org_id, bid_id, section_id null, created_by null,
  chapter,                 -- le titre du chapitre, gardé si le plan change
  passage null, place null,-- le passage visé et son rang ; null : tout le chapitre
  text,                    -- ce qu'il faut changer, avec ses mots
  status,                  -- working | done | error
  error null,
  outcome null,            -- changed | unchanged
  answer null,             -- ce que l'IA a répondu
  change jsonb null,       -- les passages avant et après, pour « Annuler la correction »
  kept bool,               -- « Garder » : le changement n'est plus montré dans le texte (ADR-106, migration 0072)
  document jsonb null,     -- le document donné pour ce changement (ADR-106, migration 0072)
  undone,
  created_at, updated_at
)

assistant_conversations (  -- l'assistant (ADR-069, migration 0049) : lue par la seule personne qui l'a eue, effacée après 90 jours
  id, org_id, user_id, channel ('text' | 'voice'), -- commencée à l'écrit ou au micro
  created_at, updated_at
)

assistant_entries (
  id, org_id, conversation_id, seq,   -- l'ordre
  kind,                    -- user | assistant | tool
  text null, tool null, args jsonb null,
  ok, facts jsonb null,    -- ce que l'outil a rendu au modèle
  cards jsonb, open null,  -- les fiches montrées, l'écran ouvert ; sur une question, les devis joints (ADR-081)
  follows uuid[],          -- les travaux lancés, ou celui dont la fin est racontée (ADR-077, migration 0053) ; index GIN
  at
)

assistant_files (         -- un fichier donné à l'assistant (ADR-085, migration 0057) ; jamais rangé : effacé après 30 jours
  id, org_id, file_id → files (cascade), created_by null,
  head text null,          -- comment il commence : de quoi savoir ce que c'est
  went_to null,            -- quote | vault | tender | library | profile | form (Word rempli, ADR-101)
  went_id null
)

assistant_notes (         -- « Retiens que… » (ADR-087, migration 0058) : à une personne, gardé jusqu'à ce qu'elle le retire
  id, org_id, user_id → users (cascade), text
)

assistant_reminders (     -- « Rappelle-moi… » (ADR-087, migration 0058)
  id, org_id, user_id → users (cascade), text,
  due_at, href null,       -- l'heure (UTC), la fiche concernée
  sent_at null, done_at null  -- e-mail parti ; « C'est fait »
)                          -- index partiel ix_assistant_reminders_to_send : ce qui reste à envoyer

quotes.by_assistant, crm_invoices.by_assistant bool default false  -- « Brouillon créé par l'assistant »

surface_reads (            -- « Heures estimées » : les zones à nettoyer d'un dossier (ADR-062), une par dossier
  id, org_id, bid_id unique,
  status text default 'ready' check (status in ('reading','ready','error')), error null, warnings jsonb,
  rows jsonb,              -- [{id, site, room, kind, area, frequency, passes, line, file, page}] ; file null : ajoutée à la main ; line : la ligne de prix, par rubrique et désignation (la même dans le BPU et le DQE)
  read_files jsonb,        -- les documents lus : la carte dit quand le DCE a changé depuis
  created_by null
)                          -- les heures proposées ne sont pas enregistrées : elles se calculent à la lecture
```

## Consultations (ADR-052)

```sql
bids.kind text default 'tender' check (kind in ('tender','consultation'))
bids.contact_name text null, bids.contact_email text null   -- le contact de l'entreprise qui consulte
bids.contact_phone, bids.client_address, bids.site_address text null   -- lus dans les documents (ADR-056)
bids.facts_sources jsonb default '{}'   -- {champ: {file, page}} où chaque information a été lue ; {title: {auto: true}} titre provisoire ; retirée quand l'utilisateur modifie le champ

consultation_reads (       -- la lecture des documents d'une consultation (ADR-056), une par dossier
  id, org_id, bid_id unique,
  status text check (status in ('reading','ready','error','waiting_credits')), error null,
  found jsonb,             -- les informations relevées (client_name, site_address…)
  price_files jsonb,       -- [{dce_file_id, path, reason}] : les documents de quantités trouvés
  created_by null
)

price_services (           -- « Ma liste de prix » : les prestations de l'entreprise
  id, org_id, name, unit check (m², ml, m³, heure, jour, forfait, u, passage, mois),
  price_cents int check (>= 0), description null, position int,
  cost_cents int null check (>= 0)   -- CRM (ADR-058) : coût de revient, pour la marge seulement
)

quotes (                   -- le devis de l'entreprise : un par dossier, ou sans dossier (CRM, ADR-058)
  id, org_id, bid_id unique null, year int, seq int, unique (org_id, year, seq),  -- « D-2026-0001 »
  status text check (status in ('drafting','ready','error')), error null,
  inclusions jsonb,        -- [{text, file, page}] : « Prestations comprises », chacune avec sa page du CCTP (ou ajoutée par l'entreprise : file et page nuls)
  custom_number text null, -- le numéro de l'entreprise (son logiciel de devis) ; null : « D-AAAA-NNNN » (ADR-056)
  added_lines jsonb default '[]',  -- lignes saisies [{label, unit, quantity, price_cents, option}] : « Prestations complémentaires », ou tout le devis forfaitaire (ADR-057)
  global_price bool default false, -- le devis montre un seul « Prix global et forfaitaire HT » (ADR-057)
  validity_days int check (1..365) default 30, vat_bp int check (0..10000) default 2000,
  file_id null, docx_file_id null, zip_file_id null,   -- PDF, Word, ZIP (devis + fichier du client rempli)
  created_by null,
  -- CRM (ADR-058) ; dans added_lines, cost_cents facultatif (coût unitaire, jamais sur le document)
  client_id null, site_id null, title text null,     -- le client, son adresse d'intervention, l'objet
  stage text default 'draft' check (stage in ('draft','sent','accepted','lost')),
  sent_at null, sent_to null, decided_at null,      -- sent_to : envoyé par e-mail depuis Pilao (ADR-077, migration 0053)
  mail_waiting jsonb null,  -- l'e-mail demandé avant que le PDF soit prêt : il part avec lui ; aussi sur crm_invoices et crm_orders
  lost_reason text null check (lost_reason in ('price','delay','competitor','no_follow_up','other')),
  issued_on date null, total_ht_cents bigint null,  -- date et total du document préparé
  -- devis importé (ADR-080, migration 0056) ; dans added_lines, price_cents négatif : une remise
  dated_on date null,        -- la date d'origine : celle du document, à la place du jour où il est préparé
  source_file_id null        -- le fichier déposé, supprimé avec le devis
)

quote_imports (            -- un devis fait avant Pilao, lu puis relu (ADR-080, migration 0056)
  id, org_id, file_id,     -- plusieurs photos : un seul PDF
  status text check (status in ('reading','ready','error','saved')), error null,
  photo bool,              -- lu sur une image : tout est à vérifier
  found jsonb null,        -- ce qui a été lu et gardé : client, numéro, date, lignes, TVA, totaux, notes [{on, text}]
  text null,               -- le texte d'un Excel ou d'un Word, montré à côté du formulaire
  quote_id null, created_by null
)

quote_links (              -- le lien par lequel un client lit et accepte un devis (ADR-093, migration 0062)
  id, org_id, quote_id -> quotes cascade,
  file_id -> files set null,        -- le PDF montré : autre que celui du devis, le lien est fermé
  token_hash char(64) unique, secret text,   -- le jeton chiffré, pour recopier le même lien
  shown jsonb,                      -- montants, objet, client et validité de cette version
  created_by -> users set null,
  answer text null check (in ('accepted','refused')), answered_at,
  signer_name, signer_role, comment, signature jsonb,   -- le tracé : des points entre 0 et 1
  ip, browser, pdf_sha256,          -- la preuve
  signed_file_id -> files set null, -- la copie signée, dans son propre fichier
  told_at, copy_sent_to, seen_at, created_at, updated_at
)

quote_questions (          -- une question du client depuis cette page
  id, org_id, link_id -> quote_links cascade, quote_id -> quotes cascade,
  text, reply_to null, told_at, answered_at, created_at, updated_at
)

client_requests (          -- la demande d'un client (ADR-095, migration 0063) : à aucune entreprise, donc sans org_id
  id, token_hash unique, secret text,   -- le jeton de sa page, chiffré
  status text check (in ('reading','draft','open','chosen','closed')), error null,
  trial bool,                       -- écrite depuis l'adresse d'essai
  text,                             -- ses mots
  need jsonb null,                  -- compris puis corrigé : métier, ville, surface, travaux, horaires, date
  priorities jsonb,                 -- ses choix, dans l'ordre
  kind check (in ('company','public','individual')), name, email, phone, address_line,
  code_hash, code_sent_at, codes_sent, code_tries,   -- le code reçu par e-mail
  opened_at, closes_on, ended_at, end_reason check (in ('client','expired','admin')), ended_told_at
)
client_request_files (id, request_id -> client_requests cascade, position, filename, mime, size_bytes, storage_key)

request_offers (           -- la place d'une entreprise sur une demande
  id, org_id, request_id -> client_requests cascade,     -- unique (request_id, org_id)
  status check (in ('invited','sending','sent','declined','expired','refused','chosen','not_chosen','ended')),
  answer_by, facts jsonb,           -- distance, travaux semblables, attestations : ce que le classement compte
  lines jsonb,                      -- le devis préparé, chaque prix avec sa source
  starts_on, message, quote_id -> quotes set null unique,
  places jsonb null                 -- après le choix : sa place sur chaque critère
)
request_settings (id, org_id unique, radius_km default 30 check (1 à 300), paused bool)
```

## CRM (ADR-058)

Toutes ces tables portent `org_id`, `created_at` et `updated_at` ; montants en centimes HT.

```sql
crm_clients (
  id, org_id, kind text check (kind in ('company','public','individual')),
  name, siret null, address_line null, postal_code null, city null, phone null, email null,
  notes null, archived_at null,      -- archivé : hors de la liste, ses devis et contrats gardés
  created_by null
)
crm_contacts (id, org_id, client_id, name, role null, email null, phone null)
crm_sites (id, org_id, client_id, name, address_line null, postal_code null, city null)  -- adresses d'intervention
crm_notes (id, org_id, client_id, body, author_id null)   -- notes datées de l'historique
crm_contracts (
  id, org_id, client_id, site_id null, year int, seq int, unique (org_id, year, seq),  -- « C-2026-0001 »
  base_number text, unique (org_id, base_number),  -- donné par la série (ADR-090, migration 0061), ne change plus
  custom_number text null, title,
  frequency_count int null, frequency_period text null check (in ('week','month','year')), frequency_note null,
  annual_price_cents bigint, billing text check (in ('monthly','quarterly','yearly')),
  starts_on date, ends_on date null, tacit_renewal bool, notice_days int,
  status text check (status in ('active','paused','stopped')),
  quote_id null, bid_id null, notes null, created_by null
)
bids.client_id null          -- le client du CRM relié au dossier (dossier gagné, consultation chiffrée)
```

### Exécution (ADR-059, lot 2)

```sql
crm_contracts.every_weeks int default 1 check (1..52)          -- le rythme : toutes les N semaines
crm_contracts.holidays text default 'skip' check (in ('skip','keep'))
crm_agents (id, org_id, name, phone null, qualification null, hourly_cost_cents null,
  contract_type null check (in ('cdi','cdd','temp','apprentice')),
  archived_at null, link_token_hash unique null, link_created_at null)  -- seule l'empreinte du lien
crm_products (id, org_id, name, unit, cost_cents default 0, archived_at null)
crm_slots (id, org_id, contract_id, position, weekday 0..6, start_time, duration_minutes 15..1440,
  agent_ids uuid[])                                   -- une plage du rythme, 14 par contrat
crm_projects (id, org_id, client_id, site_id null, title, quote_id null unique par entreprise,
  status check (in ('planned','in_progress','done','cancelled')), notes null, created_by null)
crm_visits (id, org_id, contract_id null, project_id null, day, start_time,  -- jour et heure de Paris
  duration_minutes, status check (in ('planned','done','cancelled')),
  slot_id null, slot_date null, unique (slot_id, slot_date) quand slot_id,   -- créé par le rythme
  edited bool, office_note null, agent_note null,
  closed_by_work bool)  -- annulé par la fin du chantier : « Rouvrir » le reprend (ADR-103, migration 0070)
crm_visit_agents (id, org_id, visit_id, agent_id, arrived_at null, left_at null, corrected bool,
  unique (visit_id, agent_id))                        -- pointages en UTC
crm_usages (id, org_id, visit_id, product_id, quantity numeric(10,2) > 0, agent_id null)  -- null : le bureau
```

### Chiffres (ADR-060, lot 3, migration 0040)

```sql
org_billing_settings (id, org_id unique,           -- « Facturation » du Profil
  vat_number null, capital null, registry null,    -- TVA intracommunautaire, capital, RCS ou RM
  iban null, bic null, payment_days int default 30 check (0..60),
  penalty_text default 'trois fois le taux d''intérêt légal',
  vat_regime text default 'normal' check (in ('normal','franchise')), vat_on_debits bool,
  products_markup_bp int default 0 check (0..100000),  -- produits refacturés : coût + marge
  mediator null, insurer null,                     -- médiateur (particuliers), assurance (BTP)
  invoice_prefix text default 'F', start_year null, start_seq null check (>= 1),  -- reprise d'un logiciel
  footer null,
  -- les documents (ADR-090, migration 0059)
  doc_template default 'classique' check (in ('classique','moderne','epure')),
  doc_line_numbers bool default true, doc_section_totals bool default true,
  number_year default 'yyyy' check (in ('yyyy','yy','none')), number_digits int default 4 check (3..8),
  number_separator default '-' check (in ('-','')),   -- la même écriture pour toutes les séries
  quote_prefix default 'D', credit_prefix default 'AV', order_prefix default 'BC', contract_prefix default 'C',
  quote_start_year/_seq null, credit_start_year/_seq null, order_start_year/_seq null,  -- « Commencer à »
  contract_start_year/_seq null,                   -- les contrats aussi (migration 0061)
  quotes_from timestamptz null,                    -- avant : les numéros saisis à la main ne mènent plus la série
  quote_validity_days int default 30, quote_vat_bp int default 2000, quote_deposit_bp int default 0,
  quote_terms null, payment_methods null)          -- ce qu'un nouveau devis reprend ; quotes.deposit_bp
org_mailboxes (id, org_id unique,                  -- la boîte d'envoi de l'entreprise (ADR-091, migration 0060)
  address, sender_name, host, port int, security check (in ('ssl','starttls')), username,
  secret,                                          -- mot de passe chiffré (app.core.crypto), jamais exporté
  tried_at, last_error null, last_error_at null, updated_by null -> users set null)
crm_invoices (id, org_id,
  kind check (in ('contract','quote','project','free','credit')),
  status default 'draft' check (in ('draft','issued','cancelled')),  -- payée, en retard : calculés
  series check (in ('invoice','credit')), year null, seq null, number null,  -- donnés à l'émission
  unique (org_id, series, year, seq) quand seq, unique (org_id, number) quand number,
  client_id, site_id null, contract_id null, project_id null, quote_id null,
  credited_invoice_id null unique,                 -- l'avoir et la facture qu'il annule
  quote_part null check (in ('advance','progress','balance')),
  title, period_start null, period_end null,       -- unique (contract_id, period_start) hors annulées
  issued_on null, due_on null,
  lines jsonb,       -- [{label, unit, quantity, price_cents, vat_bp, no_price?}] : figées à l'émission
  note null, total_ht_cents, total_vat_cents, total_ttc_cents,
  mentions jsonb null,                             -- les mentions de l'entreprise et du client, figées
  engagement_number null, service_code null, reverse_charge bool,  -- Chorus Pro, autoliquidation
  file_status check (in ('none','making','ready','error')), file_error null,
  pdf_file_id null, docx_file_id null,             -- PDF Factur-X et Word
  sent_at null, sent_to null, sent_how null check (in ('email','manual','chorus')),
  created_by null, issued_by null)
crm_invoice_payments (id, org_id, invoice_id, paid_on date, amount_cents > 0,
  method check (in ('transfer','cheque','cash','card','direct_debit')), note null, created_by null)
crm_invoice_reminders (id, org_id, invoice_id, sent_at, sent_to, level >= 1)  -- relances envoyées
crm_clients.vat_number null
crm_contracts.billing_timing text default 'end' check (in ('end','start'))  -- facturer à terme échu ou à échoir
crm_contracts.engagement_number null, crm_contracts.service_code null    -- client public (Chorus Pro)
crm_contracts.vat_bp int default 2000 check (0..10000)
crm_contracts.invoiced_through date null          -- dernière période mise en brouillon par la nuit
crm_products.price_cents int null check (>= 0)   -- prix de vente HT ; vide : coût + marge
```

### Logistique (ADR-061, lot 4, migration 0041)

```sql
crm_suppliers (id, org_id, name, contact_name null, email null, phone null,
  delay_days int null check (0..365), note null, archived_at null)   -- 200 au plus ; archivé, jamais supprimé s'il a des commandes
crm_products.kind text default 'product' check (in ('product','equipment'))  -- le matériel n'est jamais décompté
crm_products.supplier_id null -> crm_suppliers set null, crm_products.supplier_ref null
crm_products.brand, model, usage, standard, sheet_file_id, sheet_date, category, noise_db, last_check_on, ownership null  -- « Pour vos appels d'offres » (ADR-099)
crm_products.storage null                         -- rangement en texte libre, trié dans l'ordre naturel (A1, A2, A10)
crm_products.stock_qty numeric(10,2) default 0    -- au dépôt ; peut passer sous zéro (« à compter »)
crm_products.alert_qty numeric(10,2) null, crm_products.reorder_qty numeric(10,2) null  -- produits seulement
crm_stock_moves (id, org_id, product_id, created_at,
  kind check (in ('received','loaded','returned','count','adjust')),
  quantity numeric(10,2) check (<> 0),            -- signée : + entrée, − sortie
  order_line_id null, visit_id null, note null, user_id null, agent_id null)  -- index (org_id, product_id, created_at)
crm_orders (id, org_id, supplier_id, created_by null,
  destination default 'depot' check (in ('depot','project')), project_id null,  -- un chantier : hors stock, dans sa marge
  status default 'draft' check (in ('draft','ordered','partial','received','cancelled')),
  year null, seq null, number null,                -- BC-AAAA-NNNN donné en passant la commande ; unique (org_id, year, seq)
  ordered_on null, expected_on null, delivery_address null, note null, closed_short bool,
  sent_at null, sent_to null, sent_how null check (in ('email','other')),
  docx_file_id null, pdf_file_id null, file_status check (in ('none','making','ready','error')), file_error null,
  total_ht_cents bigint)
crm_order_lines (id, org_id, order_id -> cascade, position, product_id null,  -- null : ligne libre
  label, supplier_ref null, unit, quantity numeric(10,2) > 0, unit_cost_cents >= 0,
  received_qty numeric(10,2) default 0 check (0..quantity))           -- 100 lignes au plus
crm_pick_items (id, org_id, contract_id null, project_id null,        -- liste type : l'un des deux ; 50 lignes au plus
  product_id, quantity > 0, rhythm default 'each' check (in ('each','week','month')), position)
crm_pick_extras (id, org_id, product_id, quantity > 0, note null, agent_id null, user_id null,
  kind check (in ('added','missing')),
  visit_id null,                                   -- 'added' : ligne ajoutée à un passage (30 au plus)
  contract_id null, project_id null, reported_visit_id null,  -- 'missing' : « Il manque… » (20 au plus par passage)
  loaded_visit_id null)                            -- le manque soldé : le passage où il a été chargé
crm_pick_loads (id, org_id, visit_id -> cascade, product_id, quantity > 0, agent_id null, user_id null, created_at,
  unique (visit_id, product_id))                   -- « chargé » ; le mouvement « Chargé » porte le même visit_id
```

## Coffre-fort

```sql
compliance_documents (
  id, org_id, file_id,
  kind text,          -- kbis, rne_certificate, urssaf_vigilance, tax_compliance, cibtp_certificate, insurance_rc_pro, insurance_decennale, qualification, person_certificate, other
  issuer text, siren_on_document char(9) null,
  person_name text null, training text null,   -- person_certificate : qui, et quelle formation
  issued_at date null, valid_until date null,
  status text check (status in ('pending_review','valid','expiring','expired','mismatch')),
  extracted jsonb, confirmed_by uuid null, confirmed_at timestamptz null
)
```

## Transverses

```sql
files ( id, org_id, storage_key text, filename text, mime text, size_bytes bigint, sha256 char(64), uploaded_by uuid )

jobs ( id, org_id null, kind text, ref_id uuid, status text, progress int, error text, started_at, finished_at )

ai_calls (
  id, org_id null, bid_id null, task text, model text, prompt_version text,
  input_tokens int, output_tokens int, cost_eur numeric(10,5), latency_ms int,
  success bool, error text null, created_at
)

audit_logs ( id, org_id, user_id, action text, entity text, entity_id uuid, at timestamptz, meta jsonb )
  -- une action de Pilao depuis l'administration : user_id vide, meta = {"by": "pilao"} (lot 2)

auth_tokens ( id, org_id, user_id, kind text, token_hash char(64) unique, expires_at, used_at )
  -- kind : email_verify (48 h), invitation (7 jours), password_reset (1 heure, lot 2)

data_requests ( id, org_id, kind text, status text, due_at, requested_by -> users set null,
                platform_admin_id -> platform_admins set null,   -- suppression programmée par Pilao
                file_id, error )
```

## Points d'attention

- La dimension `vector(?)` dépend du modèle d'embeddings retenu en phase 0 : la fixer dans une migration dédiée.
- `tenders` est global (données publiques) ; `tender_matches` est par org.
- Suppression d'une org : cascade sur toutes les tables à `org_id` + suppression des fichiers S3 (job dédié).
