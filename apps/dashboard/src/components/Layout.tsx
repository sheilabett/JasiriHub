import { useState } from "react";
import type { ReactNode } from "react";
import { buildNav } from "../permissions";
import type { RouteDef } from "../permissions";
import { href } from "../router";
import { useAuthed } from "../auth/session";
import { ROLE_LABEL } from "../format";
import { Badge } from "./ui";

const GROUPS: RouteDef["group"][] = ["Workspace", "Services", "Business", "Account"];

export function Layout({ activeId, children }: { activeId: string | null; children: ReactNode }) {
  const { profile, session } = useAuthed();
  const [open, setOpen] = useState(false);
  const items = buildNav(profile);
  const activeNav = activeId === "product" ? "catalogue" : activeId;

  return (
    <div className="shell">
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <header className="topbar">
        <button
          type="button"
          className="menu-toggle"
          aria-expanded={open}
          aria-controls="primary-nav"
          onClick={() => setOpen((v) => !v)}
        >
          {open ? "Close" : "Menu"}
        </button>
        <div className="topbar-title">
          <span className="brand-mark">JasiriHub</span>
          <span className="tenant-name">{profile.tenant.name}</span>
        </div>
        <div className="topbar-user">
          <span className="user-name">{profile.user.name}</span>
          <Badge tone={profile.role === "owner" ? "good" : "neutral"}>{ROLE_LABEL[profile.role]}</Badge>
          <button type="button" className="btn btn-secondary" onClick={() => void session.logout()}>
            Sign out
          </button>
        </div>
      </header>
      <div className="shell-body">
        <nav id="primary-nav" className={`sidenav${open ? " open" : ""}`} aria-label="Main">
          {GROUPS.map((group) => {
            const groupItems = items.filter((i) => i.group === group);
            if (groupItems.length === 0) return null;
            return (
              <div className="nav-group" key={group}>
                <p className="nav-heading">{group}</p>
                <ul>
                  {groupItems.map((item) => (
                    <li key={item.id}>
                      <a
                        href={href(item.path)}
                        aria-current={item.id === activeNav ? "page" : undefined}
                        onClick={() => setOpen(false)}
                      >
                        {item.label}
                      </a>
                    </li>
                  ))}
                </ul>
              </div>
            );
          })}
        </nav>
        <main id="main" className="content" tabIndex={-1}>
          {children}
        </main>
      </div>
    </div>
  );
}
