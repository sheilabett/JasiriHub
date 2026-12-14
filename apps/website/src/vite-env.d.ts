/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_PUBLIC_WHATSAPP_NUMBER?: string;
  readonly VITE_PUBLIC_CONTACT_EMAIL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}