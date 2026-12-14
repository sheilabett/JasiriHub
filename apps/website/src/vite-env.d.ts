/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_PUBLIC_WHATSAPP_NUMBER?: string;
  readonly VITE_PUBLIC_CONTACT_EMAIL?: string;
  readonly VITE_API_BASE_URL?: string;
  readonly VITE_BASE_PATH?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}