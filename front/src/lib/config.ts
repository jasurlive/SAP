// build-time settings from front/.env
export const APP_NAME = import.meta.env.VITE_APP_NAME || 'Workbench ERP'

document.title = APP_NAME
