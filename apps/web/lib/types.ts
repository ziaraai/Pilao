// Shapes returned by the Pilao API (apps/api/app/schemas).

export type Me = {
  id: string;
  email: string;
  full_name: string | null;
  role: string;
  sees_prices: boolean; // false: neither price, cost nor margin (ADR-066)
  org: { id: string; name: string; siret: string };
  terms_current: boolean;
  modules: string[]; // the active modules (lot 3)
  support_email: string | null;
  credits: MeCredits | null; // lot 4: never a euro
};

export type MeCredits = {
  total: number;
  reference: number; // the plan's monthly credits, or its welcome credits
  prices: Record<string, number>;
};

/** GET /credits (lot 4). */
export type Credits = {
  plan: { name: string; description: string; modules: string[] };
  monthly_allowance: number;
  monthly_left: number;
  extra: number;
  total: number;
  renews_on: string;
  prices: { action: string; name: string; credits: number }[];
  history: CreditLine[];
};

export type CreditLine = {
  at: string;
  kind: "charge" | "refund" | "grant" | "welcome";
  action_name: string | null;
  bid_title: string | null;
  user_name: string | null;
  credits: number;
  reason: string | null;
};

export type CompanyLookup = {
  available: boolean;
  found: boolean;
  company: {
    name: string;
    siret: string;
    address_line: string | null;
    postal_code: string | null;
    city: string | null;
    naf_code: string | null;
  } | null;
};

export type Trade = {
  code: string;
  label: string;
  cpv_codes: string[];
  keywords: string[];
};
export type Completeness = {
  pct: number;
  missing: string[];
  missing_keys?: string[]; // identity, trades, watch… (which profile tab)
};
export type Profile = {
  trades: string[];
  cpv_codes: string[];
  keywords_include: string[];
  keywords_exclude: string[];
  departments: string[];
  max_distance_km: number | null;
  min_amount_cents: number | null;
  max_amount_cents: number | null;
  revenue_y1_cents: number | null;
  revenue_y2_cents: number | null;
  revenue_y3_cents: number | null;
  activity_y1_cents: number | null;
  activity_y2_cents: number | null;
  activity_y3_cents: number | null;
  min_score_alert: number;
  completeness: Completeness;
};

/** Where a line of the profile comes from (ADR-099); null: typed in the profile. */
export type Origin = "team" | "stock" | "contract" | "project";
/** A line of the profile's lists: its fields are in `lib/profile-columns`. */
export type ProfileItem = { id: string; origin?: Origin | null } & Record<
  string,
  unknown
>;
export type UsualPromise = {
  key: string;
  label: string;
  example: string;
  value: string | null;
};
export type Essential = {
  key: string;
  label: string;
  done: boolean;
  detail: string | null;
  where: string;
};
export type Essentials = { hidden: boolean; items: Essential[] };
export type CrmProposalKind = "staff" | "equipment" | "product" | "reference";
export type CrmProposal = {
  source: string;
  kind: CrmProposalKind;
  title: string;
  detail: string | null;
  amount_cents: number | null;
  existing: string | null;
};
export type CrmProposals = {
  items: CrmProposal[];
  dismissed: number;
  agents_without_qualification: number;
};
/** A machine or a product of the profile the stock does not have. */
export type ProfileStockLine = {
  id: string;
  kind: "equipment" | "product";
  name: string;
  detail: string | null;
};
export type ImportReport = {
  dry_run: boolean;
  total: number;
  created: number;
  errors: { row: number; message: string }[];
  ignored_columns: string[];
  skipped?: { row: number; message: string }[]; // lines already in the profile (staff, equipment)
};

export type ComplianceDoc = {
  id: string;
  file_id: string;
  kind: string;
  issuer: string | null;
  holder_name: string | null;
  /** A certificate of a person (SST, CACES…): who, and which training. */
  person_name: string | null;
  training: string | null;
  siren_on_document: string | null;
  issued_at: string | null;
  valid_until: string | null;
  validity_rule: string | null;
  status: string;
  days_left: number | null;
  alerts: string[];
  reading_status: string;
  reading_error: string | null;
  confirmed_at: string | null;
  created_at: string;
};
export type VaultSummary = {
  counts: Record<string, number>;
  attention: ComplianceDoc[];
  missing: { label: string; kinds: string[] }[];
};
export type HelpLink = { kind: string; label: string; url: string };

export type KnowledgeDoc = {
  id: string;
  file_id: string;
  kind: string;
  title: string;
  status: string;
  error: string | null;
  page_count: number | null;
  chunk_count: number;
  created_at: string;
};

export type BidKind = "tender" | "consultation";
export type Bid = {
  id: string;
  /** « consultation »: a company asks for a quote on part of a lot (ADR-052). */
  kind: BidKind;
  contact_name: string | null;
  contact_email: string | null;
  title: string;
  buyer_name: string | null;
  reference: string | null;
  deadline_at: string | null;
  status: string;
  lot_label: string | null;
  submitted_amount_cents: number | null;
  result_rank: number | null;
  result_notes: string | null;
  minutes_with_pilao: number | null;
  minutes_usual: number | null;
  created_at: string;
  /** A consultation read from its documents (25/11). */
  contact_phone?: string | null;
  client_address?: string | null;
  site_address?: string | null;
  /** Where each fact was read: {buyer_name: {file, page}}; {title: {auto: true}} for the
   * title Pilao gave until the documents are read. A field the user typed has none. */
  facts_sources?: Record<string, FactSource>;
  /** The dossier page only (the marks of its tabs); null in the list. */
  progress?: DossierProgress | null;
  /** The dossier page only: what to say of its date (ADR-075). */
  deadline?: DeadlineNote | null;
  /** Put aside from the lists, nothing lost (ADR-102). */
  archived_at?: string | null;
};
/** A line of the page « Dossiers »: the dossier and where it stands (ADR-102). */
export type BidItem = Bid & {
  done: BidStage[];
  next_step: string | null;
  waiting: boolean;
};
export type DeadlineNote = {
  /** « moved »: Pilao applied a postponement; « differs »: the DCE gives another date. */
  state: "moved" | "differs";
  by: "dce" | "comment" | "platform" | "notice" | "user" | null;
  former: string | null;
  read: string | null;
  source: Source | null;
};
export type FactSource = { file?: string; page?: number; auto?: boolean };
export type DossierProgress = {
  dce_ready: boolean;
  analysis_ready: boolean;
  memoir_ready: boolean;
  documents_ready: boolean;
  exported: boolean;
  blocking_points: number;
  /** The step « À remplir » (ADR-100): questions left, and answers or promises to accept. */
  to_fill?: number;
  to_confirm?: number;
  /** What DC1, DC2… still ask (ADR-078). */
  documents_missing?: number;
  /** BPU / DPGF / DQE of the DCE: the guided dossier shows « Prix » (ADR-053). */
  price_files?: number;
  /** Every price file read, no line left without a price. */
  prices_ready?: boolean;
};
export type MissingKind =
  "staff" | "equipment" | "certification" | "reference" | "identity" | "tender";
export type MissingFill = {
  status: "pending" | "running" | "done" | "error";
  outcome: "filled" | "not_enough" | null;
  error: string | null;
};
/** One line of the table « À remplir » (ADR-100). */
export type ToFillTheme =
  | "team"
  | "trainings"
  | "references"
  | "means"
  | "commitments"
  | "company"
  | "market";
export type ToFillState = "ok" | "todo" | "ask";
export type ToFillRow = {
  key: string;
  theme: ToFillTheme;
  label: string;
  state: ToFillState;
  /** « ask »: what is proposed. */
  value: string | null;
  origin: "profile" | "stock" | "team" | "vault" | "dossier" | "memoir" | null;
  help: string | null;
  example: string | null;
  /** How it is answered: in words here, or with a line of the profile or a file. */
  form: "words" | "staff" | "equipment" | "product" | "reference" | "vault";
  /** The page where the line of the profile or the CRM is changed. */
  change: string | null;
  /** Where the answer would serve the next tenders; null: this tender only. */
  keep_in: string | null;
  /** Of an answer given here; null: not asked yet. */
  kept: boolean | null;
  warning: string | null;
  /** The sentence of the DCE that asks it. */
  asked: { text: string; source: Source | null } | null;
  /** The chapters of the memoir that ask it, or that promise it. */
  sections: { id: string; title: string }[];
  markers: string[];
  documents: string[];
  kind: MissingKind | null;
  fill: MissingFill | null;
};
export type ToFillTable = {
  memoir_id: string | null;
  memoir_busy: boolean;
  drafted: boolean;
  rows: ToFillRow[];
};
export type ToFillChange = {
  table: ToFillTable;
  /** The chapters edited by hand where the former answer is still written. */
  left: string[];
};
/** A photo or a file read to fill a line of the profile (ADR-101). */
export type ReadKind = "equipment" | "product" | "person";
export type ReadNote = { on: string; text: string };
export type ProfileRead = {
  id: string;
  kind: ReadKind;
  status: "reading" | "ready" | "error";
  error: string | null;
  file_id: string;
  filename: string;
  mime: string;
  photo: boolean;
  /** The file goes with the line (a sheet, a CV). */
  kept: boolean;
  created_at: string;
  values: Record<string, unknown>;
  notes: ReadNote[];
  /** The line about the same thing, completed with what was read. */
  same: {
    id: string;
    name: string;
    in_stock: boolean;
    values: Record<string, unknown>;
    notes: ReadNote[];
  } | null;
};
/** The Word with yellow boxes, read back (ADR-101); nothing is saved yet. */
export type WordLineKind =
  "person" | "staff" | "equipment" | "product" | "reference";
export type WordRead = {
  other: boolean;
  answers: {
    key: string;
    label: string;
    answer: string;
    current: string | null;
    keep_in: string | null;
  }[];
  lines: {
    kind: WordLineKind;
    name: string;
    into: string | null;
    in_stock: boolean;
    line: Record<string, unknown>;
    changes: { label: string; before: string | null; after: string }[];
  }[];
  errors: { where: string; error: string }[];
  unknown: { label: string; answer: string }[];
};
export type WordSave = {
  answers: { key: string; answer: string }[];
  lines: {
    kind: WordLineKind;
    into: string | null;
    line: Record<string, unknown>;
  }[];
  keep: boolean;
};
export type WordSaved = {
  answers: number;
  lines: number;
  failed: { label: string; error: string }[];
  left: string[];
};
/** The link of a document Pilao made: `file_id` opens it in the reader. */
export type FileLink = { url: string; expires_in: number; file_id: string };

/** How a file opens on the screen (ADR-082): « word » through the PDF made of it. */
export type FileView = {
  id: string;
  filename: string;
  shown: "pages" | "word" | "sheets" | "image" | "text" | "none";
  pages: number | null;
  /** What Pilao read in it: shown when it cannot be drawn. */
  texts: { page: number; text: string }[];
  /** Opens in the browser itself; null: it can only be downloaded. */
  url: string | null;
  note: string | null;
  /** What it is the document of, and the page where it is changed. */
  record: { kind: "quote" | "invoice" | "order" | "bid"; href: string } | null;
};

export type DceFile = {
  id: string;
  file_id: string;
  path: string;
  detected_kind: string;
  kind_source: string;
  kind_confirmed: boolean;
  page_count: number | null;
  ocr_used: boolean;
  text_status: string;
  text_error: string | null;
  paginated: boolean;
};
export type DceVersion = {
  id: string;
  version: number;
  status: string;
  error: string | null;
  skipped: { path: string; reason: string }[];
  diff: {
    previous_version: number;
    added: string[];
    removed: string[];
    modified: string[];
  } | null;
  diff_summary: string | null;
  created_at: string;
  files: DceFile[];
  /** Deposited, retrieved by Pilao's robot, or an update found by its daily watch. */
  origin: "deposit" | "retrieval" | "update" | "mail" | "library";
  source_url: string | null;
  uploaded_by_name: string | null;
  /** Forgotten pieces added to this version afterwards (the last time). */
  completed_at: string | null;
};

export type RetrievalMode = "identified" | "anonymous";
export type BuyerContact = {
  first_name: string | null;
  last_name: string | null;
  email: string | null;
};
export type DceFetch = {
  id: string;
  kind: "retrieval" | "update" | "check";
  mode: RetrievalMode | null;
  status: "pending" | "running" | "done" | "error";
  outcome: string | null;
  message: string | null;
  site: string;
  created_at: string;
  finished_at: string | null;
};
export type DceWatch = {
  checked_at: string | null;
  size_label: string | null;
  deadline_at: string | null;
  failures: number;
  stopped: boolean;
};
/** Where the dossier's DCE is, and what Pilao can do there (GET /bids/{id}/dce/source). */
/** A DCE Pilao has for a notice, available to every company (ADR-064). */
export type SharedDce = { filename: string; size_bytes: number };
export type DceSource = {
  url: string | null;
  platform: string | null;
  site: string | null;
  automatic: boolean;
  home_only: boolean;
  guide: string[];
  terms_url: string | null;
  robot_enabled: boolean;
  mode: RetrievalMode | null;
  contact: BuyerContact;
  last_fetch: DceFetch | null;
  watch: DceWatch | null;
  /** The DCE Pilao has for this dossier, as long as it has none (ADR-064). */
  library: (SharedDce & { coming: boolean; error: string | null }) | null;
};
export type RetrievalSettings = {
  mode: RetrievalMode | null;
  contact: BuyerContact;
};
export type DcePage = { page: number; text: string; ocr_used: boolean };

export type Source = { file: string; page: number | null; dce_file_id: string };
export type Sourced<T> = { value: T; source: Source } | null;
export type AnalysisData = {
  key_info: {
    buyer_name: Sourced<string>;
    title: Sourced<string>;
    procedure: Sourced<string>;
    estimated_amount_eur_ht: Sourced<number>;
    duration: Sourced<string>;
    submission_deadline: Sourced<string>;
    submission_platform: Sourced<string>;
    lots: {
      number: string | null;
      title: string;
      estimated_amount_eur_ht: number | null;
      source: Source;
    }[];
  };
  site_visit: {
    mandatory: boolean | null;
    dates: string[];
    details: string | null;
    source: Source | null;
  };
  questions_deadline: Sourced<string>;
  award_criteria: {
    name: string;
    weight_pct: number | null;
    subcriteria: { name: string; weight_pct: number | null }[];
    source: Source;
  }[];
  memoir_requirements: {
    imposed_outline: string[];
    response_template_provided: boolean | null;
    max_pages: number | null;
    format_constraints: string | null;
    source: Source | null;
  };
  required_documents: { name: string; phase: string; source: Source }[];
  watch_points: {
    text: string;
    /** Short title written by the analysis (prompt 0.4.0); older ones: none. */
    title?: string | null;
    severity: "info" | "warning" | "blocking";
    source: Source;
  }[];
};
/** What the company says of one point of the analysis (ADR-068). */
export type AnalysisChange = {
  kind: "new" | "changed" | "gone";
  label: string;
  before: string | null;
  after: string | null;
  source: Source | null;
};

export type AnalysisComment = {
  id: string;
  /** A key of the points of the analysis, or « all ». */
  point: string;
  /** The item of a list it was written about. */
  item: string | null;
  /** That item today; null once it left the analysis. */
  shown_item: string | null;
  label: string;
  text: string;
  author: string | null;
  created_at: string;
  status: "reading" | "done" | "error";
  error: string | null;
  verdict: "fixed" | "company" | "kept" | "answered" | "noted" | null;
  answer: string | null;
  source: Source | null;
  set_aside: boolean;
  wider: boolean;
  undoable: boolean;
  can_keep: boolean;
  /** Noted, or left without an answer: it can be read again now (ADR-077). */
  can_validate: boolean;
  /** Not read yet: the next whole analysis takes it (ADR-074). */
  waiting: boolean;
  /** What the latest whole analysis did of it; null: none ran since. */
  follow_up:
    | "carried"
    | "conflict"
    | "newer"
    | "gone"
    | "applied"
    | "contradicted"
    | "not_found"
    | "replaced"
    | "silent"
    | null;
};
export type Analysis = {
  id: string;
  status: string;
  error: string | null;
  dce_version: number;
  data: AnalysisData | null;
  requirements: {
    id: string;
    ref: string;
    text: string;
    category: string;
    importance: string;
    source: Source | null;
  }[];
  comments: AnalysisComment[];
  /** What this analysis says that the one before did not (ADR-077). */
  changes: AnalysisChange[];
  /** Chapters are already written: they do not follow a correction by themselves. */
  memoir_started: boolean;
  warnings: string[];
  model: string | null;
  prompt_version: string | null;
  created_at: string;
  documents: {
    name: string;
    phase: string;
    compliance_kind: string | null;
    status: string;
    detail: string;
  }[];
  go_no_go: {
    score: number;
    verdict: string;
    factors: { label: string; status: string; detail: string }[];
    disclaimer: string;
  } | null;
  /** The lots of the market, when it has several (ADR-107). */
  lots?: MarketLots | null;
  /** An accord-cadre's minimum and maximum, « De 80 000 € à 170 000 € HT par an ». */
  framework_amounts?: {
    minimum_eur_ht: number | null;
    maximum_eur_ht: number | null;
    per_year: boolean | null;
    label: string;
    source: Source | null;
  } | null;
  /** The font the RC imposes on the memoir, read from its format constraints. */
  imposed_font?: { name: string | null; size: number | null } | null;
};

export type LotChoice = {
  label: string;
  amount_eur_ht: number | null;
  /** It names a trade of the company. */
  fits: boolean;
  chosen: boolean;
};
export type MarketLots = {
  /** None chosen yet: Pilao gives no opinion before. */
  asked: boolean;
  /** The DCE was read for other lots than the ones chosen. */
  read_again: boolean;
  choices: LotChoice[];
};

export type ChapterFlag = {
  type: "to_complete" | "commitment" | "number" | "name" | "length";
  text: string;
  term?: string | null; // the passage to highlight
  /** The line of « À remplir » that answers it (ADR-106); null: it asks nothing there. */
  key?: string | null;
};
export type ChapterSource = {
  chunk_id: string;
  document: string;
  page: number | null;
  used_for: string;
};
export type MemoirSection = {
  id: string;
  position: number;
  title: string;
  criterion_ref: string | null;
  criterion_weight: number | null;
  requirement_refs: string[];
  word_budget: number;
  status: string;
  error: string | null;
  content_md: string | null;
  flags: ChapterFlag[];
  sources: ChapterSource[];
  covered_refs: string[];
  edited_by_user: boolean;
  revision: number;
  /** « C'est bon »: this very text was read by the company (ADR-106). */
  read: boolean;
  /** Lot 4: relaunching this failed chapter costs nothing (its failure kept the credits). */
  relaunch_free: boolean;
  /** What the company asked to change in it (ADR-078), the oldest first. */
  comments: MemoirComment[];
};

/** A comment on a passage of the memoir (or on the chapter), and what the AI made of it. */
export type MemoirComment = {
  id: string;
  text: string;
  passage: string | null;
  place: number | null;
  status: "working" | "done" | "error";
  error: string | null;
  outcome: "changed" | "unchanged" | null;
  answer: string | null;
  /** The passages as they were rewritten: the answer is shown under them. */
  new_text: string[];
  /** The same passages before, in the same order (ADR-106). */
  old_text: string[];
  can_undo: boolean;
  undone: boolean;
  /** « Garder »: the change is the text now. */
  kept: boolean;
  created_at: string;
};
export type Revision = {
  id: string;
  revision: number;
  origin: "generated" | "edited" | "restored";
  created_at: string;
  author: string | null;
  instruction: string | null;
  model: string | null;
  words: number;
  content_md: string;
};
export type MemoirVersion = {
  id: string;
  version: number;
  status: Memoir["status"];
  created_at: string;
  chapters: number;
  drafted: number;
};
export type Memoir = {
  id: string;
  version: number;
  status: string;
  outline_source: "rc_imposed" | "org_template" | "sector_default";
  max_pages: number | null;
  word_budget: number;
  sections: MemoirSection[];
  unassigned_requirements: string[];
  conformity_status: "none" | "pending" | "ready" | "error" | "stale";
  conformity_error: string | null;
  drafted_words: number;
  estimated_pages: number | null;
  page_warning: string | null;
  layout: MemoirLayout;
  /** The memoir read by someone who did not write it (ADR-108). */
  review_status: MemoirReview["status"];
  created_at: string;
  references: {
    id: string;
    client_name: string;
    title: string;
    year: number | null;
    amount_cents: number | null;
    score: number | null;
    reasons: string[];
    selected: boolean;
  }[];
};
/** How the Word and the PDF look (ADR-108). */
export type MemoirLayout = {
  template: "bandeau" | "moderne" | "sobre" | "compact";
  cover: boolean;
  contents: boolean;
  /** The table « Correspondance avec les exigences du CCTP ». */
  requirements: boolean;
  /** Chosen by the company; else proposed by Pilao. */
  chosen: boolean;
};
export type ReviewScore = {
  criterion: string;
  /** Out of 10; null when the reader could quote nothing. */
  score: number | null;
  quote: string | null;
  section_id: string | null;
  why: string;
  improve: string;
};
export type ReviewFinding = {
  kind: "contradiction" | "unsupported" | "repeated" | "generic";
  quotes: {
    section_id: string;
    section_title: string;
    text: string;
    /** The passage that holds these words, and its place: a correction is asked on it. */
    passage: string;
    place: number;
  }[];
  text: string;
  fix: string;
};
export type MemoirReview = {
  status: "none" | "pending" | "ready" | "error" | "stale";
  error: string | null;
  scores: ReviewScore[];
  findings: ReviewFinding[];
};
/** What Pilao settled before writing (ADR-108). */
export type MemoirPreparation = {
  guiding_line: string | null;
  crossings: {
    subject: string;
    kind: string;
    facts: {
      text: string;
      file: string | null;
      page: number | null;
      dce_file_id: string | null;
    }[];
    consequence: string;
    /** say: in the memoir; ask: to the buyer; price: in the price. */
    action: "say" | "ask" | "price";
    text: string;
  }[];
  commitments: {
    text: string;
    check: string;
    state: "held" | "to_confirm" | "to_complete";
  }[];
};
export type ConformityItem = {
  requirement_ref: string;
  requirement_text: string;
  importance: string;
  source: Source | null;
  status: "covered" | "partial" | "missing";
  method: "ai" | "declared";
  excerpt: string | null;
  comment: string | null;
  section_id: string | null;
  section_title: string | null;
  target_section_id: string | null;
};
export type Conformity = {
  status: Memoir["conformity_status"];
  error: string | null;
  counts: Record<ConformityItem["status"], number>;
  items: ConformityItem[];
};
export type Company = {
  siret: string;
  siren: string;
  naf_code: string | null;
  headcount_range: string | null;
  vat_number: string;
  name: string;
  legal_form: string | null;
  address_line: string | null;
  postal_code: string | null;
  city: string | null;
  phone: string | null;
  contact_email: string | null;
  signatory_name: string | null;
  signatory_role: string | null;
  logo_file_id: string | null;
  brand_color: string | null;
};
export type TeamLine = {
  id: string;
  name: string;
  count: number;
  /** The line that stays when they are the same people. */
  kept: boolean;
};
/** How many people the company employs, and what does not add up (ADR-107). */
export type Headcount = {
  total: number | null;
  counted: number;
  official_range: string | null;
  notice: string | null;
  alike: TeamLine[][];
};
export type GeneratedDocument = {
  id: string;
  kind: string;
  status: "pending" | "ready" | "error";
  error: string | null;
  file_id: string | null;
  filename: string | null;
  size_bytes: number | null;
  to_complete: string[];
  warnings: string[];
  /** Of the memoir as laid out, when Pilao counted them. */
  pages?: number | null;
  memoir_id: string | null;
  created_at: string;
  /** The pre-filled documents: what they ask and what they say (ADR-078). */
  lines?: DocumentLine[];
  /** It holds the prices, that this account does not see: no file. */
  prices_hidden?: boolean;
};
/** A line of DC1, DC2…: missing (no value), or filled and possible to correct. */
export type DocumentLine = {
  key: string;
  label: string;
  value: string | null;
  source: string | null;
  /** Said by the company for this dossier. */
  answered: boolean;
  /** Boxes to tick: one, or several. */
  options: string[];
  several: boolean;
  drawer: MissingKind;
  help: string | null;
  example: string | null;
  /** The answer can be kept in the profile, for every dossier. */
  profile: boolean;
};
export type DocumentKind = {
  kind: string;
  label: string;
  description: string;
  latest: GeneratedDocument | null;
};
/** The amount written in the buyer's act against the one of the price file (ADR-098). */
export type CommitmentAmount = {
  state: "same" | "gap" | "no_file" | "to_price" | "no_total" | "several";
  act_ht_cents: number | null;
  price_ht_cents: number | null;
  price_file: string | null;
  note: string | null;
  /** The company typed the amount: the answer to take back to follow the price file. */
  typed_key: string | null;
};
/** An « acte d'engagement » of the DCE, and the one Pilao filled. */
export type Commitment = {
  dce_file_id: string;
  /** The buyer's own file. */
  file_id: string;
  name: string;
  lot: string | null;
  /** Of a lot the company does not answer. */
  other_lot: boolean;
  latest: GeneratedDocument | null;
  amount: CommitmentAmount | null;
  /** What the company does itself in it. */
  notes: string[];
};
export type PieceState =
  | "check"
  | "fill"
  | "complete"
  | "hand"
  | "join"
  | "wait"
  | "sign"
  | "maybe"
  | "ready";
export type PiecePart = {
  part: string;
  label: string;
  state: PieceState;
  count: number | null;
  detail: string | null;
  /** The document Pilao fills: DC1, DC2…, « commitment ». */
  kind: string | null;
  dce_file_id: string | null;
  file_id: string | null;
};
/** A piece the RC asks for, and where it stands (ADR-098). */
export type RequiredPiece = {
  name: string;
  phase: string;
  state: PieceState;
  parts: PiecePart[];
};
export type ExportCheck = {
  warnings: string[];
  to_complete: { section_id: string; title: string; items: string[] }[];
  missing_requirements: { ref: string; text: string }[];
  not_drafted: string[];
  conformity_status: string;
  estimated_pages: number | null;
  max_pages: number | null;
  frame_file: string | null; // the buyer's memoir frame to complete (ADR-051)
};
export type TenderMatch = {
  tender_id: string;
  source: "boamp" | "ted";
  title: string;
  description: string | null;
  buyer_name: string | null;
  procedure: string | null;
  contract_nature: string | null;
  cpv_codes: string[];
  departments: string[];
  estimated_amount_cents: number | null;
  published_at: string | null;
  deadline_at: string | null;
  notice_url: string | null;
  documents_url: string | null;
  lots: { number: string | null; title: string }[];
  corrections: {
    source_id: string;
    received_at: string;
    changes: Record<string, [string, string]>;
  }[];
  status: "new" | "tracked" | "dismissed";
  score: number | null;
  explanation: string | null;
  relevant_lots: string[];
  reasons: string[];
  score_error: string | null;
  dismiss_reason: string | null;
  bid_id: string | null;
  dce: SharedDce | null;
};
/** « Qui a gagné avant » (ADR-096): contracts published by public buyers. */
export type PastAward = {
  source: "decp" | "boamp";
  title: string;
  lot: string | null;
  signed_on: string | null;
  /** "notice": only the day the award was published is known. */
  dated_by: "contract" | "notice";
  ends_on: string | null;
  months: number | null;
  published_amount_cents: number | null;
  published_yearly_cents: number | null;
  /** A framework agreement: the most the buyer may order. */
  ceiling: boolean;
  offers: number | null;
  winners: { name: string | null; siret: string | null }[];
  url: string | null;
  /** An award written in words, shown as written. */
  note: string | null;
};
export type PastAwards = {
  status: "searching" | "ready" | "error" | "no_buyer";
  buyer_name: string | null;
  buyer_known: boolean;
  before: PastAward[];
  others: PastAward[];
  missing: PastAward["source"][];
};
export type TenderList = {
  items: TenderMatch[];
  total: number;
  departments: string[];
  procedures: string[];
};
export type DashboardAction = {
  level: "urgent" | "soon" | "todo";
  title: string;
  detail: string | null;
  href: string;
  button: string;
  due: string | null;
};
export type DashboardStep = {
  key: string;
  title: string;
  detail: string;
  href: string;
  done: boolean;
};
export type BidStage =
  "dce" | "analysis" | "memoir" | "prices" | "quote" | "submitted";
export type BidProgress = {
  id: string;
  title: string;
  buyer_name: string | null;
  deadline_at: string | null;
  status: string;
  /** A consultation shows its own steps (ADR-052). */
  kind?: BidKind;
  done: BidStage[];
  next_step: string | null;
  waiting: boolean;
};
export type Dashboard = {
  actions: DashboardAction[];
  getting_started: DashboardStep[];
  new_tenders: number;
  best_tenders: TenderMatch[];
  tenders_connected: boolean;
  bids: BidProgress[];
  results: {
    deposited: number;
    won: number;
    lost: number;
    submitted: number;
    success_rate: number | null;
    amount_won_cents: number;
  };
  time_saved: {
    bids: number;
    minutes_with_pilao: number;
    minutes_usual: number;
    minutes_saved: number;
  };
};
export type DataRequest = {
  id: string;
  kind: "export" | "deletion";
  status: "pending" | "ready" | "error" | "cancelled";
  error: string | null;
  file_id: string | null;
  filename: string | null;
  size_bytes: number | null;
  due_at: string | null;
  created_at: string;
};
export type Deletion = { due_at: string | null; requested_at: string | null };

export type Member = {
  id: string;
  email: string;
  full_name: string | null;
  role: "org_admin" | "org_member";
  sees_prices: boolean; // an administrator always does
  status: "active" | "invited" | "invitation_expired";
  invited_at: string | null;
  last_login_at: string | null;
  is_me: boolean;
};

export type Invitation = {
  email: string;
  full_name: string | null;
  org_name: string;
  role: string;
};

// US-1.6: profile lines proposed from the company's documents.
export type SuggestionKind =
  "human_resource" | "equipment" | "certification" | "reference";
export type ProfileSuggestion = {
  id: string;
  kind: SuggestionKind;
  data: Record<string, string | number | null>;
  missing: string[];
  document_title: string;
  page: number | null;
  heading: string | null;
  excerpt: string;
};
export type ReadJob = {
  status: "pending" | "running" | "done" | "error";
  progress: number;
  error: string | null;
  notes: string[];
  finished_at: string | null;
};
export type ProfileSuggestions = {
  job: ReadJob | null;
  documents_ready: number;
  items: ProfileSuggestion[];
};
export type AcceptResult = {
  created: number;
  errors: { id: string; message: string }[];
};

// --- Platform administration (super admin), calqué sur app/schemas/admin.py ---------------

export type AdminMe = {
  email: string;
  full_name: string | null;
  recovery_codes_left: number;
  previous_login_at: string | null;
};

export type AdminSetupSecret = {
  secret: string;
  otpauth_uri: string;
  qr_svg: string;
};

export type AdminSetupDone = { recovery_codes: string[]; me: AdminMe };

export type AdminWatchItem = {
  level: "red" | "amber";
  kind: "import" | "job" | "ai" | "inactive" | "credits" | "settings";
  title: string;
  detail: string | null;
  at: string | null;
  org_id: string | null;
};

export type AdminTimeSaved = {
  name: string;
  bids: number;
  minutes_saved: number;
  percent: number | null;
};

export type AdminOverview = {
  counters: {
    organizations: number;
    active_7d: number;
    bids_open: number;
    memoirs_done: number;
    ai_cost_month: string;
    job_errors_24h: number;
  };
  watch: AdminWatchItem[];
  more_job_issues: number;
  activity: {
    org_id: string;
    name: string;
    logins: number;
    bids: number;
    memoirs: number;
    exports: number;
  }[];
  imports: {
    source: string;
    enabled: boolean;
    status: string | null;
    started_at: string | null;
    fetched: number | null;
    created: number | null;
    error: string | null;
  }[];
  time_saved: AdminTimeSaved[];
};

export type AdminOrganizationRow = {
  id: string;
  name: string;
  city: string | null;
  created_at: string;
  users: number;
  last_activity_at: string | null;
  bids: number;
  memoirs: number;
  completeness_pct: number;
  ai_cost_month: string;
  deletion_requested: boolean;
  siret: string;
  suspended: boolean;
  suspended_at: string | null;
  suspension_reason: string | null;
  deletion_due_at: string | null;
  invitation_pending: boolean;
  modules: string[]; // its active modules (lot 3)
  plan: { id: string; name: string }; // lot 4
  credits_total: number;
};

/** A module of the registry, in the administration's catalogue (lot 3). */
export type AdminModule = {
  key: string;
  name: string;
  description: string;
  contents: string[];
  nav: string[];
  organizations: number;
};

/** A company or a user created from the administration. */
export type AdminCreated = { id: string; email_sent: boolean };

export type AdminOrgUser = {
  id: string;
  full_name: string | null;
  email: string;
  role: string;
  email_verified: boolean;
  last_login_at: string | null;
  terms_version: string | null;
  status: "active" | "unverified" | "invited" | "invitation_expired";
  invited_at: string | null;
  has_sessions: boolean;
};

export type AdminAccountState = {
  suspended_at: string | null;
  suspension_reason: string | null;
  deletion_due_at: string | null;
  deletion_by: "pilao" | "client" | null;
};

export type AdminDeletionPreview = {
  mode: "immediate" | "scheduled";
  due_at: string | null;
  pending: boolean;
  by: "pilao" | "client" | null;
};

export type AdminAuditRow = {
  id: string;
  at: string;
  admin_email: string;
  action: string;
  org_id: string | null;
  org_name: string | null;
  ip: string | null;
  meta: Record<string, unknown>;
};

export type AdminAuditPage = {
  rows: AdminAuditRow[];
  next_cursor: string | null; // pass it back as ``cursor`` for the older lines
};

export type AdminJobIssue = {
  kind: string;
  label: string;
  org_id: string | null;
  org_name: string | null;
  state: "error" | "stuck";
  at: string;
  message: string | null;
};

export type AdminFeedbackItem = {
  created_at: string;
  org_name: string;
  user_email: string | null;
  kind: string;
  page: string | null;
  message: string;
};

export type AdminOrganizationDetail = {
  identity: {
    name: string;
    siret: string;
    legal_form: string | null;
    naf_code: string | null;
    postal_code: string | null;
    city: string | null;
    created_at: string;
    trades: string[];
    departments: string[];
    last_activity_at: string | null;
    deletion_requested: boolean;
  };
  counters: {
    bids: number;
    bids_by_status: Record<string, number>;
    memoirs_done: number;
    knowledge_documents: number;
    compliance_valid: number;
    compliance_expired: number;
    completeness_pct: number;
    ai_cost_month: string;
  };
  account: AdminAccountState;
  users: AdminOrgUser[];
  ai_months: { month: string; cost: string }[];
  ai_tasks: { task: string; label: string; calls: number; cost: string }[];
  job_errors: AdminJobIssue[];
  feedback: AdminFeedbackItem[];
  modules: string[];
  plan: { id: string; name: string };
  credits_total: number;
  modules_off_plan: { added: string[]; removed: string[] };
};

export type AdminAiCosts = {
  month: string;
  months: string[];
  total: string;
  by_org: {
    org_id: string | null;
    name: string;
    calls: number;
    input_tokens: number;
    output_tokens: number;
    cost: string;
  }[];
  by_task: {
    task: string;
    label: string;
    calls: number;
    failures: number;
    avg_latency_ms: number;
    cost: string;
  }[];
  by_model: { model: string; calls: number; cost: string }[];
};

export type AdminSystem = {
  imports: {
    source: string;
    status: string;
    started_at: string;
    duration_seconds: number | null;
    fetched: number;
    created: number;
    updated: number;
    corrected: number;
    skipped: number;
    matched: number;
    error: string | null;
  }[];
  jobs: AdminJobIssue[];
};

export type AdminFeedback = {
  days: number;
  items: AdminFeedbackItem[];
  time_saved: AdminTimeSaved[];
};

/** « Suivre » a notice: its bid, or none for a company without « Réponse » (lot 3). */
export type TrackOut = { bid: Bid | null };

/** Lot 4: a plan, in the administration. */
export type AdminPlan = {
  id: string;
  name: string;
  description: string;
  modules: string[];
  monthly_credits: number;
  welcome_credits: number;
  price_note: string;
  is_default: boolean;
  archived: boolean;
  organizations: number;
};

export type AdminPlanIn = Omit<
  AdminPlan,
  "id" | "is_default" | "archived" | "organizations"
>;

export type AdminCreditPrice = {
  action: string;
  name: string;
  module: string;
  credits: number;
  default_credits: number;
  uses_30d: number;
  avg_cost_30d: string | null; // euros: the administration only
};

export type AdminOrgCredits = {
  plan: { id: string; name: string };
  monthly_allowance: number;
  monthly_left: number;
  extra: number;
  total: number;
  renews_on: string;
  history: CreditLine[];
};

// ---------- lot 5: the platform settings (ADR-044) ----------------------------------------

export type SettingOrigin = "admin" | "server";

export type AdminModelSetting = {
  task: string;
  label: string;
  model: string;
  model_name: string | null;
  source: SettingOrigin;
  server_model: string;
  price_in_eur: number | null;
  price_out_eur: number | null;
  in_catalogue: boolean | null;
  cost_30d_eur: number;
  calls_30d: number;
  updated_at: string | null;
};

export type AdminApiKey = {
  source: "admin" | "server" | "none";
  last4: string | null;
  updated_at: string | null;
  unreadable: boolean;
  server_key: boolean;
  credit: { total_usd: number; used_usd: number } | null;
};

/** What is left on an account Pilao pays with. */
export type AdminBalance = {
  unit: "usd" | "credits";
  has_key: boolean;
  left: number | null; // null: not known, `problem` says why
  total: number | null;
  renews_at: string | null;
  problem: string | null;
  notes: string[];
};

export type AdminImportSetting = {
  source: string;
  label: string;
  enabled: boolean;
  origin: SettingOrigin;
  last: {
    started_at: string;
    status: string;
    created: number;
    updated: number;
    error: string | null;
  } | null;
};

export type AdminGeneralSetting = {
  name: string;
  label: string;
  kind: "int" | "email" | "bool";
  value: number | string | boolean | null;
  server_value: number | string | boolean | null;
  source: SettingOrigin;
};

export type AdminDceRobot = {
  enabled: boolean;
  origin: SettingOrigin;
  server_value: boolean;
  succeeded_24h: number;
  failed_24h: number;
};

export type AdminSettings = {
  models: AdminModelSetting[];
  embedding_model: string;
  api_key: AdminApiKey;
  imports: AdminImportSetting[];
  general: AdminGeneralSetting[];
  dce_robot: AdminDceRobot;
  dce_mail: AdminDceMail;
  smtp: AdminSmtp;
  web_search: AdminWebSearch;
  voice: AdminVoice;
  live: AdminLive;
};

/** The conversation in real time (ADR-073): never any part of the key but its end. */
export type AdminLive = {
  enabled: boolean;
  key_source: SettingOrigin | "none";
  key_last4: string | null;
  voice: string | null;
  voice_id: string | null;
  language: string;
  speed: number;
  eagerness: LiveEagerness;
  languages: Record<string, string>; // those Pilao can speak: code, label
  tried_at: string | null;
  outdated: boolean; // tried with the settings of a former release
  eur_per_minute: number;
  last: AdminLiveLast | null;
  livekit: AdminLiveKit;
};

/** The last conversation somebody opened, whoever it was. */
export type AdminLiveLast = { at: string; ok: boolean; problem: string | null };

/** LiveKit, the second choice (ADR-094): never the secret. */
export type AdminLiveKit = {
  enabled: boolean;
  url: string | null;
  key: string | null;
  tried_at: string | null;
  service: boolean; // Pilao is waiting there now
  eur_per_minute: number;
  last: AdminLiveLast | null;
};

export type LiveEagerness = "patient" | "normal" | "eager";

/** A voice of the account, or of ElevenLabs' library (`owner`). */
export type AdminLiveVoice = {
  id: string;
  owner: string;
  name: string;
  gender: string;
  age: string;
  accent: string;
  about: string;
  sample: string | null;
  mine: boolean;
};

export type AdminLiveVoices = { voices: AdminLiveVoice[]; more: boolean };

export type AdminLiveTest = {
  ok: boolean;
  said: string | null;
  sound: string | null; // WAV in base64
  error: string | null;
  live: AdminLive;
};

export type AdminLiveKitTest = AdminLiveTest & { heard: string | null };

/** The assistant's search on the Internet (ADR-088). */
export type AdminWebSearch = { enabled: boolean };

export type AdminWebSearchTest = {
  ok: boolean;
  question: string;
  text: string;
  sites: { title: string; url: string }[];
  cost_eur: number;
  error: string | null;
};

/** The assistant's voice (ADR-071): the switch, and what the last good trial kept. */
export type AdminVoice = {
  enabled: boolean;
  listen_model: string | null;
  speak_model: string | null;
  voice: string | null;
  tried_at: string | null;
};

export type AdminVoiceTest = {
  ok: boolean;
  said: string;
  heard: string | null;
  sound: string | null; // MP3 in base64
  error: string | null;
  voice: AdminVoice;
};

/** The DCE mailbox (ADR-055): never any part of its password. */
export type MailSecurity = "ssl" | "starttls";

/** The mail server of Pilao's e-mails (ADR-091): never its password. */
export type AdminSmtp = {
  source: "admin" | "server" | "none";
  host: string;
  port: number;
  security: MailSecurity | "none";
  user: string;
  sender: string;
  sender_name: string;
  sender_address: string;
  unreadable: boolean;
  updated_at: string | null;
  tried_to: string | null;
};

/** What an e-mail of trial gave. */
export type MailTest = { ok: boolean; to: string; error: string | null };

/** The mailbox the company's documents leave by (ADR-091): never its password. */
export type CompanyMailbox = {
  active: boolean;
  can_edit: boolean;
  sender: string;
  address: string;
  sender_name: string;
  host: string;
  port: number;
  security: MailSecurity;
  username: string;
  tried_at: string | null;
  last_error: string | null;
  last_error_at: string | null;
  tried_to: string | null;
};

/** The mail server of an address, known from its provider. */
export type MailboxGuess = {
  provider: string | null;
  host: string;
  port: number;
  security: MailSecurity;
  username: string;
  help: string;
};

export type AdminDceMail = {
  enabled: boolean;
  origin: SettingOrigin;
  address: string;
  password_source: "admin" | "server" | "none";
  received_24h: number;
  to_sort: number;
};

export type AdminDceMailTest = {
  ok: boolean;
  waiting: number;
  flagged: number;
  error: string | null;
};

export type AdminCatalogueModel = {
  id: string;
  name: string;
  price_in_eur: number;
  price_out_eur: number;
  context_length: number;
};

// ---------- chiffrage (ADR-049) -----------------------------------------------------------

export type Surcharge = "none" | "night" | "sunday" | "holiday";

export type Rates = {
  hourly_rate_cents: number | null;
  night_pct: number | null;
  sunday_pct: number | null;
  holiday_pct: number | null;
  /** CRM: the hourly cost of the staff (wages + charges), for the margin only. */
  labour_cost_cents?: number | null;
};

export type PriceLine = {
  id: string;
  section: string;
  label: string;
  unit: string;
  quantity: string | null;
  /** Where the quantity comes from (ADR-107). lump_sum: left empty, a lump sum counts for 1;
   * missing: left empty, to type; none: this file gives no quantities. */
  quantity_from: "file" | "lump_sum" | "typed" | "missing" | "none";
  hourly: boolean;
  surcharge: Surcharge;
  option: boolean; // an option or PSE: priced, out of the total
  hours: string | null;
  price_cents: number | null;
  total_cents: number | null;
  source: "hours" | "price" | "hourly" | "none" | "excluded";
  /** In a rubrique set aside (consultations): neither priced nor counted. */
  excluded: boolean;
  /** « Ma liste de prix »: the service whose price was put on the line. */
  service_name: string | null;
  /** Surfaces ÷ cadences (ADR-062): proposed, never written without a click. */
  estimate?: Estimate | null;
};

export type PriceSheet = {
  id: string;
  status: "reading" | "ready" | "error";
  /** grid: the client's Excel filled cell by cell; document: a PDF or Word read page by
   * page, whose prices go to a DPGF Pilao writes (25/11). */
  mode?: "grid" | "document";
  error: string | null;
  warnings: string[];
  notes: string[];
  rate_cents: number | null;
  lines: PriceLine[];
  total_cents: number; // the offer, options left out
  options_total_cents: number;
  missing_count: number; // the lines to complete
  missing_prices: number;
  missing_quantities: number;
  excluded_sections: string[];
};

export type PriceFile = {
  dce_file_id: string;
  path: string;
  kind: string;
  fillable: boolean;
  /** An Excel to fill, or a document whose text Pilao can read (OCR included). */
  readable?: boolean;
  sheet: PriceSheet | null;
};

export type Prices = {
  rates: Rates;
  files: PriceFile[];
  cadences: Cadence[];
  surfaces: Surfaces;
};

/** « Mes cadences » (ADR-062): the m² one person cleans in an hour, by type of room. */
export type Cadence = { name: string; m2_per_hour: string };

/** One room (or group of rooms) to clean, for one work at one frequency. */
export type Zone = {
  id: string;
  site: string;
  room: string;
  kind: string;
  area: string | null;
  frequency: string; // as written in the DCE
  passes: string | null; // a year
  line: string | null; // the reference of its price line
  file: string | null; // null: added by hand
  page: number | null;
};
export type SurfaceLine = {
  ref: string;
  section: string;
  label: string;
  unit: string;
};
export type Surfaces = {
  status: "none" | "reading" | "ready" | "error";
  error: string | null;
  warnings: string[];
  /** The DCE has other documents since the reading. */
  outdated: boolean;
  zones: Zone[];
  lines: SurfaceLine[];
  area: string;
  year_hours: string;
  incomplete: number;
  missing_cadences: string[];
  to_fill: number;
};
export type Estimate = {
  hours: string | null; // for one unit of the line
  basis: string; // « par jour »
  detail: string[];
  missing: string[];
};

/** « Ma liste de prix » (ADR-052). */
export type PriceUnit =
  "m²" | "ml" | "m³" | "heure" | "jour" | "forfait" | "u" | "passage" | "mois";
export type ServiceIn = {
  name: string;
  unit: string;
  price_cents: number;
  description: string | null;
  /** CRM: its cost price, for the margin of the quotes. */
  cost_cents?: number | null;
};
export type Service = ServiceIn & { id: string };

/** The company's quote for a consultation (ADR-052). */
export type Inclusion = {
  text: string;
  file: string | null;
  page: number | null;
};
export type Quote = {
  id: string;
  /** The company's own number, or the one of its series (``proposed_number``). */
  number: string;
  /** Null: this quote never took a number of the series (its own was typed at once). */
  proposed_number?: string | null;
  status: "drafting" | "ready" | "error";
  error: string | null;
  inclusions: Inclusion[];
  validity_days: number;
  vat_bp: number;
  /** Asked with the order, a share of the total with VAT (3000 = 30 %). */
  deposit_bp?: number;
  total_ht_cents: number | null;
  vat_cents: number | null;
  total_ttc_cents: number | null;
  options_total_cents: number;
  has_pdf: boolean;
  has_docx: boolean;
  /** The prices changed since the files were made. */
  stale: boolean;
  /** Lines the company typed (30/11), and the « prix global » box. */
  added_lines?: AddedLine[];
  global_price?: boolean;
  updated_at: string;
};
export type AddedLine = {
  label: string;
  unit: string;
  quantity: string;
  price_cents: number;
  option: boolean;
  /** CRM: the unit cost, for the margin (never on the document). */
  cost_cents?: number | null;
};
export type QuoteState = {
  quote: Quote | null;
  blocking: string | null;
  /** no_prices: a lump-sum quote made of typed lines is possible (30/11). */
  blocking_code?: string | null;
  cctp: boolean;
  /** Before the first preparation: the number proposed (it follows the company's own). */
  next_number?: string | null;
  /** A price file read: else the typed lines are the whole quote. */
  price_file?: boolean;
};

/** The reading of a consultation's documents (25/11): its card and its price file. */
export type ConsultationRead = {
  status: "none" | "reading" | "ready" | "error" | "waiting_credits";
  error: string | null;
  /** The facts read (client_name, site_address…). */
  found: string[];
  /** The documents of quantities found. */
  price_files: { dce_file_id: string; path: string; reason: string }[];
  updated_at: string | null;
};

/** « Plateformes des DCE » (admin, 24/11): where the DCE are, and how Pilao gets them. */
export type AdminDcePlatformRow = {
  platform: string;
  retrieval: "robot" | "guided" | "none";
  notices: number;
  matched: number;
  dossiers: number;
};
export type AdminDcePlatforms = {
  days: number;
  org_id: string | null;
  rows: AdminDcePlatformRow[];
  totals: {
    notices: number;
    matched: number;
    dossiers: number;
    robot_dossiers: number;
  };
};

/** « Tous les DCE » (admin, ADR-063). */
export type AdminDceTrade = "cleaning" | "works" | "others";
/** Which DCE to work first (ADR-064). */
export type AdminDceRank = "urgent" | "asked" | "proposed" | "later" | "late";
export type AdminDceNotice = {
  id: string;
  title: string;
  buyer_name: string | null;
  reference: string | null;
  published_at: string | null;
  deadline_at: string | null;
  site: string;
  page_url: string | null;
  notice_url: string | null;
  guide: string[];
  message: string | null;
  origin: "robot" | "manual" | null;
  filename: string | null;
  size_bytes: number | null;
  fetched_at: string | null;
  downloaded: boolean;
  started: boolean; // files gathered by hand, not given to the companies yet (ADR-067)
  files: number;
  rank: AdminDceRank;
  dossiers: number; // the companies' dossiers that wait for it
  viewers: number; // the companies that opened or followed the notice
  proposed: number; // the companies it was proposed to, not opened yet
};
export type AdminDceList = "manual" | "robot" | "done" | "skipped";
export type AdminDceLibrary = {
  trade: AdminDceTrade;
  days: number;
  trades: { trade: AdminDceTrade; label: string; enabled: boolean }[];
  robot_enabled: boolean;
  collecting: boolean;
  full: boolean; // no room left on the server: the robot waits
  removable: number; // already downloaded, what « Libérer la place » removes
  counts: Record<AdminDceList, number>;
  ranks: Record<AdminDceRank, number>; // of the ones to take by hand
  done_bytes: number;
  new: number;
  uploads: AdminDceUpload[]; // of every trade
} & Record<AdminDceList, AdminDceNotice[]>;

/** The key of the Windows program « Pilao DCE » (ADR-105): never the key itself. */
export type AdminDceDeskKey = {
  created_at: string | null; // null: no key
  used_at: string | null;
};

/** A file after its last part (ADR-065): being checked, or refused; or left halfway. */
export type AdminDceUpload = Omit<DceUpload, "status"> & {
  status: "receiving" | "checking" | "error";
  tender_id: string;
  title: string;
  filename: string;
  size_bytes: number;
  sent_bytes: number;
};
export type AdminDceFileKind =
  | "rc"
  | "cctp"
  | "ccap"
  | "ae"
  | "bpu"
  | "dpgf"
  | "dqe"
  | "annex"
  | "plan"
  | "other";
/** One file of a DCE (ADR-067). */
export type AdminDceFile = {
  id: string;
  kind: AdminDceFileKind;
  path: string; // with its folders
  size_bytes: number;
  note: string | null;
  received: boolean; // false: only its name is known
};
/** A notice opened: its DCE, file by file. */
export type AdminDceContents = {
  notice: AdminDceNotice;
  trade: AdminDceTrade;
  state: AdminDceList;
  status: "none" | "draft" | "done";
  files: AdminDceFile[];
  uploads: AdminDceUpload[];
};
export type DceUpload = {
  id: string;
  status: "checking" | "error";
  error: string | null;
};

/** The administration's bell: a client waits for this DCE (ADR-064). */
export type AdminNotification = {
  id: string;
  title: string;
  buyer_name: string | null;
  deadline_at: string | null;
  trade: AdminDceTrade;
  dossiers: number;
  since: string;
  robot: boolean; // the robot takes it this evening
};
export type AdminNotifications = { count: number; items: AdminNotification[] };

/** The company's DCE e-mail address (ADR-055). */
export type DceMail = { address: string; active: boolean };

/** An e-mail received on that address, waiting « À classer ». */
export type InboundMail = {
  id: string;
  received_at: string;
  sender: string;
  subject: string;
  kind: "dce" | "notice";
  attachments: string[];
  skipped: { path: string; reason: string }[];
  links: string[];
  suggested_bid: { id: string; title: string } | null;
  note: string | null;
};

/** A platform's notice that the DCE changed, shown in the dossier's DCE step. */
export type DceNotice = {
  id: string;
  received_at: string;
  sender: string;
  subject: string;
  links: string[];
};

// ---------- CRM (ADR-058) -----------------------------------------------------------------

export type ClientKind = "company" | "public" | "individual";

export type CrmClientItem = {
  id: string;
  kind: ClientKind;
  name: string;
  city: string | null;
  phone: string | null;
  open_quotes: number;
  active_contracts: number;
  signed_ht_cents: number;
  /** Lot 3: HT issued over 365 days (credit notes deducted), TTC still to collect. */
  invoiced_12m_ht_cents: number;
  to_collect_ttc_cents: number;
};

export type CrmContact = {
  id: string;
  name: string;
  role: string | null;
  email: string | null;
  phone: string | null;
};

export type CrmSite = {
  id: string;
  name: string;
  address_line: string | null;
  postal_code: string | null;
  city: string | null;
};

export type CrmHistoryItem = {
  kind: "quote" | "contract" | "bid" | "note";
  id: string;
  at: string;
  title: string;
  detail: string | null;
};

export type CrmClient = {
  id: string;
  kind: ClientKind;
  name: string;
  siret: string | null;
  address_line: string | null;
  postal_code: string | null;
  city: string | null;
  phone: string | null;
  email: string | null;
  notes: string | null;
  /** Lot 3: printed on its invoices. */
  vat_number: string | null;
  archived_at: string | null;
  contacts: CrmContact[];
  sites: CrmSite[];
  history: CrmHistoryItem[];
};

export type CompanyFound = {
  siret: string;
  name: string;
  address_line: string | null;
  postal_code: string | null;
  city: string | null;
};

export type CompanySearch = { available: boolean; results: CompanyFound[] };

/** A quote seen by the CRM (ADR-058): a lump-sum quote, or a consultation's (``bid_id``). */
export type QuoteStage = "draft" | "sent" | "accepted" | "lost";
export type LostReason =
  "price" | "delay" | "competitor" | "no_follow_up" | "other";
export type QuoteFlag = "follow_up" | "expiring" | "expired";
export type CrmQuote = Quote & {
  client_id: string | null;
  client_name: string | null;
  site_id: string | null;
  title: string | null;
  stage: QuoteStage;
  by_assistant: boolean; // made by the assistant (ADR-069): said while it is a draft
  sent_at: string | null;
  sent_to: string | null; // sent by e-mail from Pilao (ADR-077)
  decided_at: string | null;
  lost_reason: LostReason | null;
  issued_on: string | null;
  valid_until: string | null;
  flags: QuoteFlag[];
  /** null: a cost is missing, or the quote has a price file. */
  margin_bp: number | null;
  costs_missing: boolean;
  bid_id: string | null;
  contract_id: string | null;
  source_file_id: string | null; // imported (ADR-080): the file it came from
  /** Its link and the client's answer (ADR-093): on its page only, null without any link. */
  client?: ClientAnswer | null;
};

/** What a client's link still allows (ADR-093). */
export type QuoteLinkState =
  "open" | "expired" | "changed" | "accepted" | "refused";
export type ClientAnswer = {
  link: QuoteLinkState | null;
  answer: "accepted" | "refused" | null;
  answered_at: string | null;
  signer_name: string | null;
  signer_role: string | null;
  comment: string | null;
  signed_file_id: string | null;
  copy_sent_to: string | null;
  /** False: the quote was taken back since; what was signed is kept. */
  this_version: boolean;
  questions: {
    id: string;
    text: string;
    reply_to: string | null;
    asked_at: string;
    answered_at: string | null;
  }[];
};

/** The quote as its client opens it, without account (ADR-093). */
export type QuotePage = {
  state: QuoteLinkState;
  company: {
    name: string;
    phone: string | null;
    email: string | null;
    has_logo: boolean;
  };
  number: string;
  title: string | null;
  client_name: string | null;
  individual: boolean;
  total_ht_cents: number | null;
  vat_bp: number;
  vat_cents: number | null;
  total_ttc_cents: number | null;
  deposit_bp: number;
  options_total_cents: number;
  issued_on: string | null;
  valid_until: string | null;
  pages: number;
  answered_at: string | null;
  signer_name: string | null;
  signed_copy: boolean;
  questions: { text: string; asked_at: string }[];
};

/** « Importer un devis » (ADR-080): a quote made before, read then checked. */
export type ImportNote = { on: string; text: string };
export type FoundClient = Partial<
  Record<
    | "name"
    | "siret"
    | "address_line"
    | "postal_code"
    | "city"
    | "email"
    | "phone"
    | "contact_name",
    string
  >
>;
export type QuoteFound = {
  client: FoundClient;
  site_address: string | null;
  title: string | null;
  number: string | null;
  issued_on: string | null;
  validity_days: number;
  lines: AddedLine[];
  vat_bp: number;
  total_ht_cents: number;
  written_ht_cents: number | null;
  written_ttc_cents: number | null;
  notes: ImportNote[];
};
export type QuoteImport = {
  id: string;
  status: "reading" | "ready" | "error" | "saved";
  error: string | null;
  file_id: string;
  filename: string;
  mime: string;
  photo: boolean;
  created_at: string;
  found: QuoteFound | null;
  clients: { id: string; name: string }[];
  number_taken: string | null;
  quote_id: string | null;
};
export type CrmQuoteStats = {
  pending_count: number;
  pending_ht_cents: number;
  accepted_year_ht_cents: number;
  success_rate_bp: number | null;
  average_margin_bp: number | null;
};
export type CrmQuotes = { stats: CrmQuoteStats; items: CrmQuote[] };

/** A maintenance contract of the CRM (ADR-058). */
export type ContractStatus = "active" | "paused" | "stopped";
export type Billing = "monthly" | "quarterly" | "yearly";
export type Period = "week" | "month" | "year";
export type ContractFlag = "notice_soon" | "renewal_soon";
export type CrmContract = {
  id: string;
  number: string;
  proposed_number: string;
  client_id: string;
  client_name: string;
  site_id: string | null;
  site_name: string | null;
  title: string;
  frequency_count: number | null;
  frequency_period: Period | null;
  frequency_note: string | null;
  annual_price_cents: number;
  billing: Billing;
  starts_on: string;
  ends_on: string | null;
  tacit_renewal: boolean;
  notice_days: number;
  status: ContractStatus;
  notes: string | null;
  /** The end of the current term (a tacit renewal moves it). */
  term_end: string | null;
  /** The last day to give notice. */
  notice_deadline: string | null;
  flags: ContractFlag[];
  quote_id: string | null;
  bid_id: string | null;
  /** The rhythm (lot 2): every N weeks, public holidays skipped or kept. */
  every_weeks: number;
  holidays: HolidayMode;
  /** Lot 3: invoiced at the end (terme échu) or the start (terme à échoir) of a period. */
  billing_timing: "end" | "start";
  engagement_number: string | null;
  service_code: string | null;
  vat_bp: number;
  /** The calendar year's visits, cancelled ones left out. */
  visits_year_done: number;
  visits_year_planned: number;
};
export type CrmContracts = {
  stats: {
    active_count: number;
    active_yearly_cents: number;
    renewal_soon_count: number;
    visits_month_done: number;
    visits_month_planned: number;
    late_count: number;
  };
  items: CrmContract[];
};

/** The CRM's home: four figures, then what needs doing. */
export type CrmDashboard = {
  cards: {
    pending_count: number;
    pending_ht_cents: number;
    accepted_month_ht_cents: number;
    active_contracts: number;
    active_yearly_cents: number;
    success_rate_bp: number | null;
    /** The day's visits (lot 2), not cancelled, and those done. */
    today_count: number;
    today_done: number;
    /** Lot 3: À facturer, À encaisser (dont en retard), Encaissé ce mois, CA de l'année. */
    draft_ht_cents: number;
    to_collect_ttc_cents: number;
    late_ttc_cents: number;
    collected_month_cents: number;
    revenue_year_ht_cents: number;
    revenue_last_year_same_day_ht_cents: number;
  };
  todo: {
    kind:
      | "quote_follow_up"
      | "quote_expiring"
      | "quote_accepted"
      | "quote_refused"
      | "quote_question"
      | "client_request"
      | "contract_notice"
      | "won_without_contract"
      | "visit_not_clocked"
      | "visit_without_agent"
      | "invoice_ready"
      | "invoice_late"
      | "project_to_invoice"
      | "stock_to_order"
      | "stock_to_count"
      | "order_late"
      | "missing_without_visit";
    id: string;
    title: string;
    detail: string;
    href: string;
  }[];
  /** No client, quote or contract yet: the first steps are shown. */
  empty: boolean;
  /** Lot 3: the works under way and their budget used. */
  projects: ProjectProgress[];
};
export type ProjectProgress = {
  id: string;
  title: string;
  client_name: string;
  cost_cents: number | null;
  planned_cost_cents: number | null;
  budget_bp: number | null;
};

/** The CRM's execution (ADR-059): the team, the rhythm, the visits, the works. */
export type HolidayMode = "skip" | "keep";
export type ContractType = "cdi" | "cdd" | "temp" | "apprentice";
export type CrmAgent = {
  id: string;
  name: string;
  phone: string | null;
  qualification: string | null;
  contract_type: ContractType | null;
  hourly_cost_cents: number | null;
  archived: boolean;
  has_link: boolean;
  link_created_at: string | null;
};
export type ProductKind = "product" | "equipment";
export type CrmProduct = {
  id: string;
  name: string;
  unit: string;
  cost_cents: number;
  /** Lot 3: its sale price, if the company gives one. */
  price_cents: number | null;
  archived: boolean;
  /** Lot 4 (ADR-061): the stock. Quantities are "12.00". */
  kind: ProductKind;
  supplier_id: string | null;
  supplier_name: string | null;
  supplier_ref: string | null;
  storage: string | null;
  stock_qty: string;
  alert_qty: string | null;
  reorder_qty: string | null;
  /** What a buyer asks about it: the profile takes it from here (ADR-099). */
  brand: string | null;
  model: string | null;
  usage: string | null;
  standard: string | null;
  sheet_file_id: string | null;
  sheet_date: string | null;
  category: string | null;
  noise_db: number | null;
  last_check_on: string | null;
  ownership: "owned" | "rented" | null;
};
export type CrmSlot = {
  id?: string;
  weekday: number;
  start_time: string;
  duration_minutes: number;
  agent_ids: string[];
};
export type CrmSchedule = {
  every_weeks: number;
  holidays: HolidayMode;
  slots: CrmSlot[];
  planned_minutes_per_month: number;
};
export type VisitState =
  "upcoming" | "in_progress" | "done" | "late" | "cancelled";
export type VisitStatus = "planned" | "done" | "cancelled";
export type CrmVisitAgent = {
  agent_id: string;
  name: string;
  arrived_at: string | null;
  left_at: string | null;
  corrected: boolean;
};
export type CrmVisit = {
  id: string;
  day: string;
  start_time: string;
  duration_minutes: number;
  status: VisitStatus;
  state: VisitState;
  contract_id: string | null;
  project_id: string | null;
  client_name: string;
  title: string;
  address: string | null;
  agents: CrmVisitAgent[];
  office_note: string | null;
  agent_note: string | null;
  edited: boolean;
  worked_minutes: number;
};
export type CrmUsage = {
  id: string;
  product_id: string;
  product_name: string;
  unit: string;
  quantity: string;
  agent_name: string | null;
};
export type CrmVisitDetail = CrmVisit & { usages: CrmUsage[] };
export type CrmToday = {
  day: string;
  visits: CrmVisit[];
  count: number;
  done: number;
  in_progress: number;
  late: number;
};
export type ProjectStatus = "planned" | "in_progress" | "done" | "cancelled";
export type CrmProject = {
  id: string;
  client_id: string;
  client_name: string;
  site_id: string | null;
  site_name: string | null;
  title: string;
  notes: string | null;
  status: ProjectStatus;
  quote_id: string | null;
  next_day: string | null;
  worked_minutes: number;
  visits: CrmVisit[];
};
export type CrmProjects = { items: CrmProject[] };
export type ContractFollowUp = {
  planned_minutes_per_month: number;
  worked_minutes_month: number;
  worked_minutes_12m: number;
  period_start: string;
  period_days: number;
  revenue_cents: number;
  cost_cents: number | null;
  margin_bp: number | null;
  costs_missing: boolean;
  quote_margin_bp: number | null;
  bid_hours: string | null;
};
export type ProjectFigures = {
  sold_minutes: number | null;
  worked_minutes: number;
  cost_cents: number | null;
  amount_ht_cents: number | null;
  margin_bp: number | null;
  costs_missing: boolean;
  /** Lot 3: the cost planned in its quote and the share used (10 000 = 100 %). */
  planned_cost_cents: number | null;
  budget_bp: number | null;
  /** Lot 4: what was delivered on the work (received × price), inside cost_cents. */
  purchases_cents: number;
};

/** The agent's page (`/a/[token]`): never a price, a cost, a phone or an e-mail. */
export type AgentUsage = {
  id: string;
  product_name: string;
  unit: string;
  quantity: string;
};
export type AgentVisit = {
  id: string;
  day: string;
  start_time: string;
  end_time: string;
  client_name: string;
  title: string;
  address: string | null;
  colleagues: string[];
  office_note: string | null;
  my_arrived_at: string | null;
  my_left_at: string | null;
  agent_note: string | null;
  usages: AgentUsage[];
  can_arrive: boolean;
  can_leave: boolean;
  can_note: boolean;
  /** « Il manque… » reported from this visit (lot 4), and whether one can be reported now. */
  missing?: AgentMissing[];
  can_report?: boolean;
};
export type AgentPage = {
  agent_name: string;
  days: { day: string; visits: AgentVisit[] }[];
  /** `kind` (lot 4): a machine is offered for « Il manque… », never as a product used. */
  products: { id: string; name: string; unit: string; kind: ProductKind }[];
  /** Today's and tomorrow's lists « à emporter » (lot 4). */
  picks?: AgentPickDay[];
};

// ---------- CRM, lot 3 « Chiffres » (ADR-060) ---------------------------------------------

export type VatRegime = "normal" | "franchise";
export type BillingSettings = {
  vat_number: string | null;
  capital: string | null;
  registry: string | null;
  iban: string | null;
  bic: string | null;
  payment_days: number;
  penalty_text: string;
  vat_regime: VatRegime;
  vat_on_debits: boolean;
  products_markup_bp: number;
  mediator: string | null;
  insurer: string | null;
  footer: string | null;
  /** The last invoice issued this year, and the number the next one will take. */
  last_number: string | null;
  next_number: string;
};

/** « Devis et factures » (ADR-090): how the documents look, are numbered and start. */
export type SeriesKey = "quote" | "invoice" | "credit" | "order" | "contract";
export type SeriesNumbers = {
  prefix: string;
  /** The counter the series would give now, and what the next document takes. */
  next: number;
  next_number: string;
  last_number: string | null;
  /** Quotes: the number the company typed itself, which leads for now. */
  follows: string | null;
};
export type DocumentSettings = {
  template: "classique" | "moderne" | "epure";
  line_numbers: boolean;
  section_totals: boolean;
  number_year: "yyyy" | "yy" | "none";
  number_digits: number;
  number_separator: "-" | "";
  quote: SeriesNumbers;
  invoice: SeriesNumbers;
  credit: SeriesNumbers;
  order: SeriesNumbers;
  contract: SeriesNumbers;
  quote_validity_days: number;
  quote_vat_bp: number;
  quote_deposit_bp: number;
  quote_terms: string | null;
  payment_methods: string | null;
  vat_regime: VatRegime;
  has_logo: boolean;
  brand_color: string | null;
};

export type InvoiceKind = "contract" | "quote" | "project" | "free" | "credit";
export type InvoiceStatus = "draft" | "issued" | "cancelled";
export type InvoiceState =
  "draft" | "issued" | "sent" | "partly_paid" | "paid" | "cancelled";
export type LineOrigin =
  "free" | "contract" | "quote" | "deduction" | "hours" | "product" | "credit";
export type PaymentMethod =
  "transfer" | "cheque" | "cash" | "card" | "direct_debit";
export type QuotePart = "advance" | "progress" | "balance";
export type FileStatus = "none" | "making" | "ready" | "error";

export type InvoiceLine = {
  label: string;
  unit: string;
  quantity: string;
  price_cents: number;
  vat_bp: number;
  origin: LineOrigin;
  flag: "no_price" | null;
  total_cents: number;
};
export type InvoiceLineInput = Omit<InvoiceLine, "total_cents" | "origin"> & {
  origin?: Exclude<LineOrigin, "credit">;
};
export type InvoicePayment = {
  id: string;
  paid_on: string;
  amount_cents: number;
  method: PaymentMethod;
  note: string | null;
  created_at: string;
};
export type InvoiceReminder = {
  id: string;
  sent_at: string;
  sent_to: string;
  level: number;
};
export type Invoice = {
  id: string;
  kind: InvoiceKind;
  status: InvoiceStatus;
  state: InvoiceState;
  late: boolean;
  by_assistant: boolean; // made by the assistant (ADR-069)
  number: string | null;
  title: string;
  client_id: string;
  client_name: string;
  client_kind: string;
  site_id: string | null;
  contract_id: string | null;
  quote_id: string | null;
  project_id: string | null;
  credited_invoice_id: string | null;
  credit_note_id: string | null;
  credited_number: string | null;
  quote_part: QuotePart | null;
  period_start: string | null;
  period_end: string | null;
  issued_on: string | null;
  due_on: string | null;
  lines: InvoiceLine[];
  vat: { vat_bp: number; base_cents: number; vat_cents: number }[];
  total_ht_cents: number;
  total_vat_cents: number;
  total_ttc_cents: number;
  paid_cents: number;
  remaining_cents: number;
  note: string | null;
  engagement_number: string | null;
  service_code: string | null;
  reverse_charge: boolean;
  file_status: FileStatus;
  file_error: string | null;
  sent_at: string | null;
  sent_to: string | null;
  sent_how: "email" | "manual" | "chorus" | null;
  /** A mention the law asks for and nobody typed: issuing waits for it. */
  missing: { key: string; label: string; href: string }[];
  payments: InvoicePayment[];
  reminders: InvoiceReminder[];
  reminder_due: number | null;
  created_at: string;
};
export type InvoiceItem = {
  id: string;
  kind: InvoiceKind;
  state: InvoiceState;
  late: boolean;
  number: string | null;
  title: string;
  client_id: string;
  client_name: string;
  issued_on: string | null;
  due_on: string | null;
  total_ht_cents: number;
  total_ttc_cents: number;
  remaining_cents: number;
  file_status: Invoice["file_status"];
  created_at: string;
};
export type Invoices = {
  stats: {
    draft_count: number;
    draft_ht_cents: number;
    to_collect_ttc_cents: number;
    late_count: number;
    late_ttc_cents: number;
    collected_month_cents: number;
  };
  items: InvoiceItem[];
};
export type QuoteBilling = {
  agreed_cents: number | null;
  invoiced_cents: number;
  drafts_cents: number;
  remaining_cents: number | null;
  /** The deposit the quote asked for (3000 = 30 %). */
  deposit_bp?: number;
  invoices: InvoiceItem[];
};
export type ProjectTime = {
  start: string;
  end: string;
  minutes: number;
  rate_cents: number | null;
  products: {
    name: string;
    unit: string;
    quantity: string;
    price_cents: number | null;
  }[];
};
export type InvoiceEmail = {
  to: string | null;
  recipients: { name: string; email: string }[];
  subject: string;
  message: string;
  /** Who it comes from, as the client reads it (ADR-091). */
  sender: string;
  level: number | null;
};

export type Stats = {
  year: number;
  figures: {
    revenue_ht_cents: number;
    cost_cents: number | null;
    costs_missing: boolean;
    margin_bp: number | null;
    collected_cents: number;
  };
  months: {
    month: number;
    contracts_cents: number;
    quotes_cents: number;
    free_cents: number;
  }[];
  sources: {
    contracts_cents: number;
    quotes_cents: number;
    free_cents: number;
  };
  top_clients: { client_id: string; name: string; revenue_ht_cents: number }[];
  profitability: {
    kind: "contract" | "project";
    id: string;
    label: string;
    client_name: string;
    sold_cents: number | null;
    invoiced_cents: number;
    cost_cents: number | null;
    margin_bp: number | null;
    href: string;
  }[];
  agents: {
    agent_id: string;
    name: string;
    minutes: number;
    days: number;
    cost_cents: number | null;
  }[];
  quotes: {
    success_rate_bp: number | null;
    average_decision_days: number | null;
    won_ht_cents: number;
    lost_ht_cents: number;
    average_margin_bp: number | null;
  };
  contracts: {
    recurring_yearly_cents: number;
    recurring_monthly_cents: number;
    visits_done: number;
    visits_planned: number;
  };
};

export type PayrollLine = {
  visit_id: string;
  day: string;
  client_name: string;
  title: string;
  arrived_at: string;
  left_at: string | null;
  minutes: number;
  corrected: boolean;
  to_fix: boolean;
};
export type Payroll = {
  month: string;
  agents: {
    agent_id: string;
    name: string;
    minutes: number;
    night_minutes: number;
    sunday_minutes: number;
    holiday_minutes: number;
    days: number;
    cost_cents: number | null;
    to_fix: number;
    lines: PayrollLine[];
  }[];
};

// ---------- CRM, lot 4 (ADR-061): stock, suppliers, orders, lists « à emporter » ----------

export type StockState = "ok" | "to_order" | "to_count";
export type StockFilter = "all" | "order" | "count" | "equipment" | "archived";
export type StockRow = {
  product: CrmProduct;
  need: string;
  on_order: string;
  state: StockState;
  suggested: string | null;
};
export type StockList = {
  rows: StockRow[];
  articles: number;
  to_order: number;
  to_count: number;
};
export type MoveKind = "count" | "received" | "loaded" | "returned" | "adjust";
export type StockMove = {
  id: string;
  created_at: string;
  kind: MoveKind;
  quantity: string;
  what: string;
  who: string | null;
};
export type StockMoves = { items: StockMove[]; more: boolean };

export type CrmSupplier = {
  id: string;
  name: string;
  contact_name: string | null;
  email: string | null;
  phone: string | null;
  delay_days: number | null;
  note: string | null;
  archived: boolean;
  orders: number;
};

export type OrderStatus =
  "draft" | "ordered" | "partial" | "received" | "cancelled";
export type CrmOrderLine = {
  id: string;
  product_id: string | null;
  label: string;
  supplier_ref: string | null;
  unit: string;
  quantity: string;
  unit_cost_cents: number;
  received_qty: string;
  total_cents: number;
  /** The article's cost now: a different price proposes an update on reception. */
  product_cost_cents: number | null;
};
export type CrmOrder = {
  id: string;
  number: string | null;
  status: OrderStatus;
  late: boolean;
  supplier: { id: string; name: string; email: string | null };
  destination: "depot" | "project";
  project: { id: string; title: string } | null;
  ordered_on: string | null;
  expected_on: string | null;
  delivery_address: string | null;
  note: string | null;
  closed_short: boolean;
  sent_at: string | null;
  sent_to: string | null;
  sent_how: string | null;
  file_status: "none" | "making" | "ready" | "error";
  file_error: string | null;
  total_ht_cents: number;
  lines: CrmOrderLine[];
  lines_received: number;
  created_at: string;
};
export type PreparedOrders = { orders: CrmOrder[]; without_supplier: string[] };

export type Rhythm = "each" | "week" | "month";
export type PickItem = {
  id: string;
  product_id: string;
  product_name: string;
  unit: string;
  kind: ProductKind;
  quantity: string;
  rhythm: Rhythm;
};
export type PickSource = "item" | "added" | "missing";
export type VisitPick = {
  product_id: string;
  product_name: string;
  unit: string;
  kind: ProductKind;
  storage: string | null;
  quantity: string;
  sources: PickSource[];
  added_ids: string[];
  notes: string[];
  loaded_qty: string | null;
  loaded_by: string | null;
  returned_qty: string;
};
export type PickLine = {
  product_id: string;
  name: string;
  unit: string;
  kind: ProductKind;
  storage: string | null;
  quantity: string;
  loaded: boolean;
  parts: {
    visit_id: string;
    client_name: string;
    start_time: string;
    quantity: string;
  }[];
  missing: boolean;
};
export type PickList = {
  agent_id: string | null;
  agent_name: string;
  visits: {
    id: string;
    start_time: string;
    client_name: string;
    title: string;
  }[];
  lines: PickLine[];
  loaded: number;
  total: number;
};
export type PickDay = {
  day: string;
  week: { day: string; to_load: number }[];
  lists: PickList[];
};

/** The agent's phone: today's and tomorrow's lines, never a price. */
export type AgentPickLine = {
  product_id: string;
  name: string;
  unit: string;
  kind: ProductKind;
  storage: string | null;
  quantity: string;
  loaded: boolean;
  clients: string[];
  missing: boolean;
};
export type AgentPickDay = { day: string; lines: AgentPickLine[] };
export type AgentMissing = {
  id: string;
  product_name: string;
  unit: string;
  quantity: string;
  note: string | null;
  loaded: boolean;
};

// ---------- the search of the CRM (ADR-066) ----------

export type SearchKind =
  | "client"
  | "contract"
  | "project"
  | "quote"
  | "invoice"
  | "order"
  | "bid"
  | "agent"
  | "product"
  | "supplier";

export type CrmSearchItem = {
  kind: SearchKind;
  id: string;
  title: string;
  detail: string;
  href: string;
};

export type CrmSearchResult = {
  items: CrmSearchItem[];
  more: SearchKind[]; // the kinds with other records than those listed
};

// ---------- the clients' requests (marketplace, ADR-095) ----------

export type RequestPriority =
  "price" | "experience" | "date" | "distance" | "papers";
export type RequestKind = "company" | "public" | "individual";

export type RequestAccess = {
  open: boolean;
  individuals: boolean;
  trades: { code: string; label: string }[];
};
export type Town = { postal_code: string; name: string };

export type RequestService = {
  label: string;
  times: number;
  per: "week" | "month" | "year" | "once";
};
export type RequestNeed = {
  trade: string | null;
  title: string;
  postal_code: string | null;
  city: string | null;
  surface_m2: number | null;
  details: string[];
  schedule: string | null;
  starts_on: string | null;
  services: RequestService[];
  question: { text: string; choices: string[] } | null;
  answer: string | null;
};
export type RequestFile = { id: string; name: string; image: boolean };

export type ReceivedOffer = {
  id: string;
  company: string;
  state: "open" | "updating" | "accepted" | "refused" | "over";
  url: string | null;
  total_ht_cents: number;
  total_ttc_cents: number;
  monthly_ht_cents: number | null;
  starts_on: string | null;
  km: number | null;
  message: string | null;
  is_new: boolean;
  sent_at: string;
  reason: string;
  scores: { key: RequestPriority; label: string; score: number }[];
};

/** The client's own page, opened by its address. */
export type ClientRequest = {
  status: "reading" | "draft" | "open" | "chosen" | "closed";
  error: string | null;
  text: string;
  need: RequestNeed | null;
  files: RequestFile[];
  priorities: RequestPriority[];
  kind: RequestKind | null;
  name: string | null;
  email: string | null;
  phone: string | null;
  address_line: string | null;
  code_sent: boolean;
  individuals: boolean;
  closes_on: string | null;
  end_reason: "client" | "expired" | "admin" | null;
  offers: ReceivedOffer[];
  asked: number;
  waiting: number;
};

export type RequestOfferStatus =
  | "invited"
  | "sending"
  | "sent"
  | "declined"
  | "expired"
  | "refused"
  | "chosen"
  | "not_chosen"
  | "ended";

export type CompanyRequestItem = {
  id: string;
  title: string;
  city: string | null;
  km: number | null;
  status: RequestOfferStatus;
  received_at: string;
  answer_by: string;
  total_ht_cents: number | null;
};
export type CompanyRequests = { items: CompanyRequestItem[]; waiting: number };

export type PreparedLine = {
  label: string;
  unit: string;
  quantity: string;
  price_cents: number | null;
  source: string | null;
  to_check: boolean;
};
export type CompanyRequest = CompanyRequestItem & {
  trade: string | null;
  client_name: string | null;
  kind: RequestKind | null;
  postal_code: string | null;
  text: string;
  need: RequestNeed;
  files: RequestFile[];
  reasons: string[];
  prepared: boolean;
  lines: PreparedLine[];
  starts_on: string | null;
  message: string | null;
  vat_bp: number;
  quote_id: string | null;
  quote_number: string | null;
  quote_error: string | null;
  contact: {
    name: string | null;
    email: string | null;
    phone: string | null;
    address: string | null;
  } | null;
  places: { key: string; label: string; place: number; among: number }[] | null;
};
export type RequestSettings = {
  radius_km: number;
  paused: boolean;
  town: string | null;
  trades: string[];
  has_prices: boolean;
};

export type AdminRequest = {
  id: string;
  title: string;
  trade: string | null;
  city: string | null;
  kind: RequestKind | null;
  status: ClientRequest["status"];
  end_reason: ClientRequest["end_reason"];
  trial: boolean;
  opened_at: string;
  companies: { name: string; status: RequestOfferStatus }[];
  quotes: number;
};
export type AdminRequests = {
  open: boolean;
  individuals: boolean;
  trial_url: string;
  companies: number;
  drafts: number;
  items: AdminRequest[];
};
