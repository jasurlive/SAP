// shapes of what the Django API returns (see back/apps/*/serializers.py)

export type Role = 'admin' | 'manager' | 'member' | 'viewer'

export type User = {
  id: number
  username: string
  first_name: string
  last_name: string
  email: string
  role: Role
  is_active: boolean
  display_name: string
  last_login: string | null
  date_joined: string
}

export type FieldType =
  | 'text' | 'textarea' | 'email' | 'url' | 'phone' | 'integer' | 'decimal'
  | 'date' | 'datetime' | 'boolean' | 'select' | 'multiselect' | 'reference' | 'computed'
  | 'user' | 'file' | 'rollup'

export type RollupDef = { link: string; agg: 'count' | 'sum' | 'min' | 'max' | 'avg'; field: string; filter: string }
export type FileInfo = { id: string; name: string; size: number; content_type: string }
export type Person = { id: number; name: string; active: boolean }

export type ResultType = 'decimal' | 'integer' | 'text' | 'date' | 'boolean'

export type Option = { value: string; label: string }
export type Validators = Record<string, unknown>

// the validator settings a field can carry (back/apps/builder/fieldtypes.py VALIDATORS)
export type Rules = {
  min_length?: number
  max_length?: number
  pattern?: string
  pattern_message?: string
  min_value?: number
  max_value?: number
  decimal_places?: number
  min_date?: string
  max_date?: string
  no_past?: boolean
  no_future?: boolean
  allowed_domains?: string[]
  min_choices?: number
  max_choices?: number
  must_be_true?: boolean
  unique?: boolean
}

export type FieldDef = {
  id: number
  key: string
  label: string
  type: FieldType
  required: boolean
  help_text: string
  placeholder: string
  default: unknown
  options: Option[]
  validators: Validators
  reference_page: string | null
  reference_page_title: string | null
  width: 'full' | 'half' | 'third'
  show_in_list: boolean
  section: string
  position: number
  // expressions (back/apps/core/expr.py); empty = no condition
  visible_when: string
  required_when: string
  readonly_when: string
  // computed fields only
  expression: string
  result_type: ResultType | ''
  // rollup fields only: summary of the records of `reference_page` whose `link` field points here
  rollup: RollupDef | null
  // link fields only: records of this page sit inside the linked record (one per page)
  is_parent_link: boolean
}

export type StatusCategory = 'open' | 'active' | 'done' | 'cancelled'

export type StatusInfo = { key: string; label: string; color: string; category: StatusCategory; is_initial: boolean }

export type WorkflowInfo = {
  key: string
  label: string
  has_transitions: boolean
  statuses: StatusInfo[]
  transitions: { key: string; label: string }[]
}

export type RuleDef = {
  id: number
  condition: string
  message: string
  field_key: string
  applies_on: string[]
  active: boolean
  position: number
}

// a workflow as the builder edits it: GET/PUT /status-profiles/<key>/
export type StatusDef = {
  key: string
  label: string
  category: StatusCategory
  color: string
  is_initial: boolean
  owner_can_edit: boolean
  locks_record: boolean
  allow_delete: boolean
  editable_fields: string[]
}

export type TransitionDef = {
  key: string
  label: string
  source: string | null
  target: string
  min_role: 'member' | 'manager' | 'admin'
  owner_only: boolean
  condition: string
  require_note: boolean
  required_fields: string[]
  validate: boolean
  confirm_text: string
  style: 'default' | 'primary' | 'danger'
}

export type StatusProfile = {
  id: number
  key: string
  label: string
  description: string
  is_system: boolean
  statuses: StatusDef[]
  transitions: TransitionDef[]
  pages: { slug: string; title: string }[]
  status_counts: Record<string, number>
  updated: string
}

export type PageDef = {
  id: number
  slug: string
  title: string
  description: string
  parent: string | null // slug of the page this one sits inside; pages nest as deep as needed
  module: string
  icon: string
  number_pattern: string
  number_reset: 'never' | 'yearly' | 'monthly'
  number_example: string
  title_field: string
  status_profile: string
  workflow_enabled: boolean
  is_published: boolean
  position: number
  created: string
  updated: string
  record_count: number
  permissions: { can_create: boolean; can_manage_records: boolean; can_design: boolean }
  fields?: FieldDef[]
  workflow?: WorkflowInfo
  rules?: RuleDef[]
  status_counts?: Record<string, number>
  // only on a single page (GET /pages/<slug>/)
  ancestors?: PageLink[]
  children?: (PageLink & { description: string; is_published: boolean; record_count: number; child_count: number })[]
}

export type PageLink = { slug: string; title: string; icon: string }

export type RefInfo = { id: number; number: string; title: string }

export type Transition = {
  key: string
  label: string
  to: string
  to_label: string
  style: 'default' | 'primary' | 'danger'
  require_note: boolean
  confirm: string
}

export type RecordRow = {
  id: number
  number: string
  title: string
  status: string
  status_label: string
  status_color: string
  data: Record<string, unknown>
  refs: Record<string, RefInfo>
  people: Record<string, Person>
  files: FileInfo[]
  version: number
  created: string
  updated: string
  created_by: { id: number; name: string } | null
  updated_by: { id: number; name: string } | null
  // only on a single record (GET records/<id>/), not in lists
  permissions?: { can_edit: boolean; can_delete: boolean; transitions: Transition[]; editable_fields: string[] }
  // the records this one sits inside, top first (page is null when it can't be opened)
  ancestors?: { id: number; number: string; title: string; page: PageLink | null }[]
  // in child tables: how many records sit inside this one
  inside?: number
}

// GET records/<id>/children/: records inside a record, per page whose parent link points here
export type ChildGroup = {
  page: PageLink & { title_field: string; workflow_enabled: boolean }
  field: { key: string; label: string }
  title_label: string
  columns: FieldDef[]
  count: number
  can_create: boolean
  records: RecordRow[]
}

// POST records/preview/: the server's verdict on unsaved values
export type PreviewResult = {
  errors: Record<string, string[]>
  computed: Record<string, unknown>
  hidden: string[]
  readonly: string[]
  required: string[]
}

export type AuditEvent = {
  id: number
  action: 'created' | 'updated' | 'status' | 'deleted'
  action_label: string
  record_id: number | null
  record_number: string
  record_title: string
  page: { slug: string; title: string }
  actor: { id: number; name: string } | null
  changes: Record<string, [unknown, unknown]>
  note: string
  created: string
}

export type ValidatorSpec = { name: string; label: string; kind: 'int' | 'number' | 'bool' | 'string' | 'regex' | 'date' | 'list' | 'extensions'; help: string }

export type RelatedGroup = {
  page: { slug: string; title: string; icon: string }
  field: { key: string; label: string }
  count: number
  can_create: boolean
  records: { id: number; number: string; title: string; status: string; status_label: string; status_color: string; workflow: boolean; updated: string }[]
}

export type Schema = {
  types: { value: FieldType; label: string; validators: string[]; needs_options: boolean; needs_reference: boolean; computed: boolean; rollup: boolean }[]
  rollup_aggregates: RollupDef['agg'][]
  icon_packs: string[]
  validators: ValidatorSpec[]
  result_types: ResultType[]
  functions: { name: string; help: string }[]
  roles: string[]
  status_categories: Option[]
  transition_styles: Option[]
  number_tokens: string[]
  limits: { text_max: number; textarea_max: number; pattern_max: number; max_options: number }
  icons: string[]
  widths: Option[]
}

export type Dashboard = {
  tiles: {
    slug: string
    title: string
    description: string
    module: string
    parent: string | null
    icon: string
    is_published: boolean
    workflow_enabled: boolean
    count: number
    by_status: Record<string, number>
    waiting: number
  }[]
  totals: { records: number; pages: number; users: number }
  inbox: { my_open: number; to_approve?: number }
  per_day: { date: string; count: number }[]
  recent: AuditEvent[]
}

export type Meta = {
  app_name: string
  accounts: { roles: Option[]; password_min_length: number; simple_passwords: boolean }
  records: { actions: Option[] }
}
