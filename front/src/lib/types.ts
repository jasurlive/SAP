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
  | 'date' | 'datetime' | 'boolean' | 'select' | 'multiselect' | 'reference'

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
}

export type PageDef = {
  id: number
  slug: string
  title: string
  description: string
  module: string
  icon: string
  number_prefix: string
  title_field: string
  workflow_enabled: boolean
  is_published: boolean
  position: number
  created: string
  updated: string
  record_count: number
  permissions: { can_create: boolean; can_manage_records: boolean; can_design: boolean }
  fields?: FieldDef[]
}

export type RefInfo = { id: number; number: string; title: string }

export type Transition = { to: string; label: string }

export type RecordRow = {
  id: number
  number: string
  title: string
  status: 'active' | 'draft' | 'submitted' | 'approved' | 'rejected'
  status_label: string
  data: Record<string, unknown>
  refs: Record<string, RefInfo>
  version: number
  created: string
  updated: string
  created_by: { id: number; name: string } | null
  updated_by: { id: number; name: string } | null
  permissions: { can_edit: boolean; can_delete: boolean; transitions: Transition[] }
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

export type ValidatorSpec = { name: string; label: string; kind: 'int' | 'number' | 'bool' | 'string' | 'regex' | 'date' | 'list'; help: string }

export type Schema = {
  types: { value: FieldType; label: string; validators: string[]; needs_options: boolean; needs_reference: boolean }[]
  validators: ValidatorSpec[]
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
    icon: string
    is_published: boolean
    workflow_enabled: boolean
    count: number
    by_status: Record<string, number>
  }[]
  totals: { records: number; pages: number; users: number }
  inbox: { my_open: number; to_approve?: number }
  per_day: { date: string; count: number }[]
  recent: AuditEvent[]
}

export type Meta = {
  app_name: string
  accounts: { roles: Option[]; password_min_length: number }
  records: { statuses: Option[]; actions: Option[] }
}
