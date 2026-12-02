interface ImportMetaEnv {
  // "/api" when the app and API share an origin (production), "http://localhost:8000/api" in dev
  readonly VITE_API_URL?: string
  readonly VITE_APP_NAME?: string
  // "false" hides the extra themes (linen, matte, sage, hygge, spruce, fjord); anything else keeps them
  readonly VITE_ENABLE_EXTRA_THEMES?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
