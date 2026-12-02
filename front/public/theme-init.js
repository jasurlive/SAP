// set the theme before first paint so dark mode doesn't flash light (a file, not inline, so the CSP can forbid inline scripts)
// data-extra on the <script> tag comes from VITE_ENABLE_EXTRA_THEMES (front/.env)
try {
  var themes = ['light', 'dark']
  if (document.currentScript && document.currentScript.dataset.extra !== 'false') themes.push('linen', 'matte', 'sage', 'hygge', 'spruce', 'fjord')
  var saved = localStorage.getItem('theme')
  document.documentElement.dataset.theme =
    themes.indexOf(saved) !== -1 ? saved : matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
} catch (e) {}
