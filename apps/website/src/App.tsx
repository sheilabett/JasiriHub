import { useEffect, useState } from "react";

const logoSrc = `${import.meta.env.BASE_URL}jasirihub-logo.svg`;

const services = [
  { slug: "whatsapp-ai", number: "01", icon: "✳", title: "WhatsApp AI Automation", short: "Automate customer enquiries, order taking, bookings and follow-ups.", detail: "Turn everyday customer conversations into organised business workflows. Give customers quick answers, capture orders and bookings, and keep your team informed through your own WhatsApp Business number.", features: ["Instant answers to common customer questions", "Order and booking capture", "Follow-up reminders and staff handover", "Owner alerts and conversation visibility"] },
  { slug: "workflow-automation", number: "02", icon: "⌘", title: "Business Workflow Automation", short: "Connect spreadsheets, email, CRMs and business applications.", detail: "Reduce repetitive administration by connecting the tools your team already uses. We map the process, remove unnecessary manual steps and build workflows that move information reliably.", features: ["Spreadsheet and email automation", "CRM and business app integrations", "Approvals, notifications and task routing", "Reliable workflows with clear exception handling"] },
  { slug: "sales-payments", number: "03", icon: "↗", title: "Sales and Payment Automation", short: "Automate sales records, payment matching and reporting.", detail: "Bring sales and payment information together so your team spends less time matching transactions and preparing reports. Start with a focused workflow and expand as your operations grow.", features: ["Sales and transaction data capture", "M-PESA payment matching workflows", "Reconciliation exception reporting", "Automated summaries and operational reports"] },
  { slug: "test-automation", number: "04", icon: "✓", title: "AI and Software Test Automation", short: "Automate repetitive testing, API validation and quality workflows.", detail: "Improve software quality with practical test automation and AI-assisted quality workflows. Keep test assertions deterministic while using intelligent tools to accelerate analysis and coverage.", features: ["Web, mobile and API test automation", "Regression and end-to-end testing", "Performance and reliability testing", "AI-assisted test design and failure analysis"] },
];

const demos = [
  { number: "01", title: "WhatsApp AI customer assistant", description: "A sample assistant that answers common customer questions and routes requests to the right next step.", tag: "Customer communication" },
  { number: "02", title: "WhatsApp-to-order automation", description: "A demonstration of turning a customer conversation into a structured order request for staff review.", tag: "Sales workflow" },
  { number: "03", title: "M-PESA sales reconciliation", description: "A sample workflow for matching payment records against sales and highlighting exceptions for review.", tag: "Payments & reporting" },
];

/** The business dashboard is published next to this site (see deploy-pages workflow). */
const DASHBOARD_URL = `${import.meta.env.BASE_URL}dashboard/`;

function App() {
  const [route, setRoute] = useState(() => window.location.hash.replace(/^#\/?/, "") || "home");
  const [menuOpen, setMenuOpen] = useState(false);
  const [formState, setFormState] = useState<FormState>({ kind: "idle" });
  const apiBaseUrl = import.meta.env.VITE_API_BASE_URL?.replace(/\/+$/, "");
  const whatsappNumber = import.meta.env.VITE_PUBLIC_WHATSAPP_NUMBER?.replace(/\D/g, "");
  const contactEmail = import.meta.env.VITE_PUBLIC_CONTACT_EMAIL;
  const whatsappUrl = whatsappNumber ? `https://wa.me/${whatsappNumber}?text=Hi%2C%20I%20need%20business%20automation%20services.` : undefined;

  useEffect(() => {
    const syncRoute = () => { setRoute(window.location.hash.replace(/^#\/?/, "") || "home"); setMenuOpen(false); window.scrollTo(0, 0); };
    window.addEventListener("hashchange", syncRoute);
    return () => window.removeEventListener("hashchange", syncRoute);
  }, []);

  const submitEnquiry = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const formElement = event.currentTarget;
    const form = new FormData(formElement);
    const field = (name: string) => String(form.get(name) ?? "").trim();

    if (!apiBaseUrl) {
      setFormState({ kind: "unavailable" });
      return;
    }

    setFormState({ kind: "sending" });
    // Free hosting can sleep; after a few seconds tell the visitor why it is slow.
    const slowTimer = window.setTimeout(() => setFormState(state => (state.kind === "sending" ? { kind: "sending", slow: true } : state)), 5000);
    const controller = new AbortController();
    const abortTimer = window.setTimeout(() => controller.abort(), 90000);
    try {
      const response = await fetch(`${apiBaseUrl}/api/v1/enquiries`, {
        signal: controller.signal,
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          business_name: field("business"),
          contact_person: field("person"),
          email: field("email"),
          phone: field("phone"),
          business_type: field("type"),
          needs: field("needs"),
          website: field("website"),
        }),
      });
      if (response.status === 202) {
        formElement.reset();
        setFormState({ kind: "sent" });
      } else if (response.status === 422) {
        setFormState({ kind: "error", message: "Please check your email address and phone number (for example +254700000000), then try again." });
      } else if (response.status === 429) {
        setFormState({ kind: "error", message: "You have sent several requests recently. Please try again later or contact us directly." });
      } else {
        setFormState({ kind: "error", message: "We could not send your request right now. Please try again or contact us directly." });
      }
    } catch {
      setFormState({ kind: "error", message: "We could not reach the server. Please check your connection or contact us directly." });
    } finally {
      window.clearTimeout(slowTimer);
      window.clearTimeout(abortTimer);
    }
  };

  const navLink = (path: string, label: string) => <a href={`#/${path}`} onClick={() => setMenuOpen(false)}>{label}</a>;
  const selectedService = services.find(item => route === `services/${item.slug}`);

  return (
    <main id="home">
      <header className="site-header">
        <a className="brand" href="#/home" aria-label="JasiriHub home"><img src={logoSrc} alt="JasiriHub" /></a>
        <button className="menu-toggle" aria-label="Toggle navigation" aria-expanded={menuOpen} onClick={() => setMenuOpen(!menuOpen)}>{menuOpen ? "✕" : "☰"} <span>Menu</span></button>
        <nav className={menuOpen ? "nav-links is-open" : "nav-links"} aria-label="Main navigation">
          {navLink("home", "Home")}
          <div className="nav-services"><a href="#/services" onClick={() => setMenuOpen(false)}>Services <span>⌄</span></a><div className="service-dropdown">{services.map(s => <a key={s.slug} href={`#/services/${s.slug}`} onClick={() => setMenuOpen(false)}>{s.title}</a>)}</div></div>
          {navLink("demonstrations", "Demonstrations")}
          {navLink("contact", "Contact")}
          <a className="nav-login" href={DASHBOARD_URL} onClick={() => setMenuOpen(false)}>Log in</a>
          <a className="nav-signup" href={`${DASHBOARD_URL}#/signup`} onClick={() => setMenuOpen(false)}>Sign up</a>
          <a className="nav-cta" href="#/contact" onClick={() => setMenuOpen(false)}>Book a consultation <span>↗</span></a>
        </nav>
      </header>

      {route === "home" || route === "" ? <>
        <section className="hero home-hero">
          <div className="hero-copy">
            <div className="eyebrow"><span className="eyebrow-dot" /> JASIRIHUB · DARE TO AUTOMATE</div>
            <h1>Empowering Businesses Through <em>AI &amp; Automation</em></h1>
            <p className="hero-lead">We unlock the potential of artificial intelligence to revolutionize your business operations—from strategy to full implementation.</p>
            <div className="hero-actions"><a className="button button-primary" href="#/contact">Book a Free Consultation <span>↗</span></a><a className="quiet-link" href="#/services">Explore Our Solutions <span>↓</span></a></div>
            <div className="hero-highlights">
              <article className="hero-highlight"><span className="highlight-icon">✳</span><div><strong>AI Consulting</strong><small>Expert guidance for successful AI implementation.</small></div></article>
              <article className="hero-highlight"><span className="highlight-icon">↗</span><div><strong>Operational Efficiency</strong><small>Achieve greater efficiency and reduce manual errors.</small></div></article>
              <article className="hero-highlight"><span className="highlight-icon">◎</span><div><strong>Custom Solutions</strong><small>Bespoke AI solutions for your unique business needs.</small></div></article>
            </div>
          </div>
          <div className="hero-art" aria-label="Illustration of connected business workflows"><div className="art-orbit orbit-one"/><div className="art-orbit orbit-two"/><div className="art-core"><img src={logoSrc} alt=""/><strong>Dare to automate.</strong><small>People, process & technology</small></div><div className="art-card card-message"><span className="mini-icon">✳</span><div><b>Customer enquiry</b><small>Answered automatically</small></div><span className="status-dot"/></div><div className="art-card card-order"><span className="order-check">✓</span><div><b>Workflow complete</b><small>Your team is up to date</small></div></div><div className="art-tag"><span>↗</span> More time to grow</div></div>
          <div className="hero-bottom"><span>BUILT FOR AMBITIOUS BUSINESSES</span><span className="bottom-line"/><span>SMARTER WORK STARTS HERE</span></div>
        </section>

        <section className="section services-home" id="services"><div className="section-topline"><span>01 / WHAT WE DO</span><span>FOUR WAYS TO WORK SMARTER</span></div><div className="section-heading"><div><p className="eyebrow">OUR SERVICES</p><h2>Less manual work.<br/><em>More room to grow.</em></h2></div><p>We design practical automation around the way your business works—connecting conversations, tools and processes.</p></div><div className="service-grid">{services.map(s=><article className="service-card" key={s.slug}><span className="service-number">{s.number}</span><div className="service-icon">{s.icon}</div><h3>{s.title}</h3><p>{s.short}</p><a href={`#/services/${s.slug}`}>Explore service <span>↗</span></a></article>)}</div></section>

        <section className="approach-section"><div className="approach-inner"><div className="approach-heading"><p className="eyebrow">02 / HOW IT WORKS</p><h2>From busywork to <em>better work.</em></h2><p>A straightforward process, built around your goals and your team's day-to-day reality.</p></div><ol className="process-list"><li><span>01</span><div><h3>Tell us what takes too much time</h3><p>We listen to your goals and understand your current process.</p></div></li><li><span>02</span><div><h3>We identify opportunities</h3><p>We find the right tasks and handoffs to automate.</p></div></li><li><span>03</span><div><h3>We build and test your solution</h3><p>We validate the workflow against real business rules.</p></div></li><li><span>04</span><div><h3>We deploy and support</h3><p>We help you launch, learn and improve over time.</p></div></li></ol></div></section>

        <section className="section demos-section"><div className="section-topline"><span>03 / SEE IT IN ACTION</span><span>ILLUSTRATIVE DEMONSTRATIONS</span></div><div className="section-heading"><div><p className="eyebrow">DEMONSTRATIONS</p><h2>See what <em>automation can do.</em></h2></div><p>Explore sample workflows that show how everyday business tasks can become simpler and more connected.</p></div><div className="demo-grid">{demos.map(d=><article className="demo-card" key={d.number}><span className="demo-number">{d.number}</span><span className="demo-tag">{d.tag}</span><h3>{d.title}</h3><p>{d.description}</p><span className="demo-label">DEMONSTRATION · NOT A CLIENT CASE STUDY</span></article>)}</div></section>
        <ContactSection whatsappUrl={whatsappUrl} email={contactEmail} onSubmit={submitEnquiry} state={formState}/>
      </> : null}

      {route === "services" ? <section className="page-shell"><p className="eyebrow">JASIRIHUB SERVICES</p><h1>Automation that <em>moves you forward.</em></h1><p className="page-lead">Choose a service to explore how we can help your business work smarter.</p><div className="service-grid">{services.map(s=><article className="service-card" key={s.slug}><span className="service-number">{s.number}</span><div className="service-icon">{s.icon}</div><h3>{s.title}</h3><p>{s.short}</p><a href={`#/services/${s.slug}`}>View service <span>↗</span></a></article>)}</div></section> : null}

      {selectedService ? <section className="page-shell service-detail"><a className="back-link" href="#/services">← All services</a><p className="eyebrow">SERVICE {selectedService.number} / JASIRIHUB</p><div className="detail-icon">{selectedService.icon}</div><h1>{selectedService.title}</h1><p className="page-lead">{selectedService.detail}</p><h2>What we can help with</h2><ul className="feature-list">{selectedService.features.map(f=><li key={f}><span>✓</span>{f}</li>)}</ul><a className="button button-primary" href="#/contact">Discuss this service <span>↗</span></a></section> : null}

      {route === "demonstrations" ? <section className="page-shell"><p className="eyebrow">JASIRIHUB DEMONSTRATIONS</p><h1>Practical ideas. <em>Real workflows.</em></h1><p className="page-lead">These are illustrative demonstrations to help you understand what is possible. They are not claims of completed client deployments.</p><div className="demo-grid">{demos.map(d=><article className="demo-card" key={d.number}><span className="demo-number">{d.number}</span><span className="demo-tag">{d.tag}</span><h3>{d.title}</h3><p>{d.description}</p><span className="demo-label">ILLUSTRATIVE DEMO</span></article>)}</div><a className="button button-primary" href="#/contact">Request a demonstration <span>↗</span></a></section> : null}

      {route === "dashboard" ? <section className="page-shell dashboard-page"><p className="eyebrow">JASIRIHUB CLIENT AREA</p><div className="detail-icon">▦</div><h1>Your business, <em>in sync.</em></h1><p className="page-lead">Log in to manage your business with JasiriHub: your catalogue, team and the services on your plan.</p><div className="dashboard-preview"><span>CLIENT DASHBOARD</span><strong>New to JasiriHub?</strong><p>Create a business account, choose a plan and start with a free trial. We review every new account before switching on your services. Prefer to talk first? Our team is happy to help.</p><a href="#/contact">Talk to our team ↗</a></div><div className="hero-actions"><a className="button button-primary" href={`${DASHBOARD_URL}#/signup`}>Sign up</a><a className="button" href={DASHBOARD_URL}>Log in</a></div></section> : null}

      {route === "contact" ? <section className="page-shell contact-page"><p className="eyebrow">LET'S TALK</p><h1>Tell us what you'd like to <em>automate.</em></h1><p className="page-lead">No account needed. Share a little about your business and we'll get back to you.</p><ContactSection whatsappUrl={whatsappUrl} email={contactEmail} onSubmit={submitEnquiry} state={formState}/></section> : null}

      <footer><a className="footer-brand" href="#/home"><img src={logoSrc} alt="JasiriHub"/></a><p>Dare to automate.</p><small>© {new Date().getFullYear()} JasiriHub. All rights reserved.</small></footer>
    </main>
  );
}

type FormState = { kind: "idle" } | { kind: "sending"; slow?: boolean } | { kind: "sent" } | { kind: "unavailable" } | { kind: "error"; message: string };

function FormStatus({ state, email, whatsappUrl }: { state: FormState; email?: string; whatsappUrl?: string }) {
  const direct = email || whatsappUrl ? <> You can also reach us {email ? <>at <a href={`mailto:${email}`}>{email}</a></> : null}{email && whatsappUrl ? " or " : null}{whatsappUrl ? <a href={whatsappUrl} target="_blank" rel="noreferrer">on WhatsApp</a> : null}.</> : null;
  if (state.kind === "sending" && state.slow) return <p className="form-status" role="status">Still sending. Our server is waking up, which can take up to a minute the first time. Please keep this page open.</p>;
  if (state.kind === "sent") return <p className="form-status form-status-ok" role="status">Thank you. We have received your request and will get back to you soon.</p>;
  if (state.kind === "unavailable") return <p className="form-status form-status-error" role="alert">Online requests are not available yet.{direct ?? " Please check back soon."}</p>;
  if (state.kind === "error") return <p className="form-status form-status-error" role="alert">{state.message}{direct}</p>;
  return null;
}

function ContactSection({ whatsappUrl, email, onSubmit, state }: { whatsappUrl?: string; email?: string; onSubmit: (event: React.FormEvent<HTMLFormElement>) => void; state: FormState }) {
  return <section className="contact-section" id="contact"><div className="contact-orb"/><div className="contact-inner"><div className="contact-copy"><p className="eyebrow">04 / START A CONVERSATION</p><h2>Ready to make work <em>work better?</em></h2><p>Tell us what is taking too much time. We'll help you find a smarter way to do it.</p><div className="contact-actions">{whatsappUrl ? <a className="button button-light" href={whatsappUrl} target="_blank" rel="noreferrer">Chat with us on WhatsApp ↗</a> : <span className="contact-pending">WhatsApp contact details are being configured.</span>}{email ? <a className="contact-email" href={`mailto:${email}`}>{email}</a> : null}</div></div><form className="consult-form" onSubmit={onSubmit}><h3>Book a free consultation</h3><div className="hp-field" aria-hidden="true"><label>Leave this field empty<input name="website" type="text" tabIndex={-1} autoComplete="off"/></label></div><label>Business name<input name="business" required maxLength={200} placeholder="Your business name"/></label><label>Contact person<input name="person" required placeholder="Your name"/></label><div className="form-row"><label>Email<input name="email" type="email" required placeholder="you@example.com"/></label><label>WhatsApp number<input name="phone" type="tel" required maxLength={25} placeholder="+254..."/></label></div><label>Type of business<input name="type" required placeholder="e.g. Retail, professional services"/></label><label>What would you like to automate?<textarea name="needs" required minLength={5} maxLength={3000} rows={4} placeholder="Tell us about the task or process..."/></label><FormStatus state={state} email={email} whatsappUrl={whatsappUrl}/><button className="button button-light form-submit" type="submit" disabled={state.kind === "sending"}>{state.kind === "sending" ? "Sending…" : "Send consultation request ↗"}</button><small>Your details are used to respond to your enquiry. No account is required.</small></form></div></section>;
}

export default App;
