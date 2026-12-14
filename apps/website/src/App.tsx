import { useState } from "react";

const capabilities = [
  { number: "01", title: "Answer product questions", description: "Help shoppers find styles, sizes, colours and store information through the shop’s own WhatsApp number." },
  { number: "02", title: "Capture clear order requests", description: "Turn conversations into organised order requests, with customers confirming the details before the shop proceeds." },
  { number: "03", title: "Keep your team in the loop", description: "Send order alerts to the right people and make it easy for staff to step into a conversation." },
];

const services = [
  { number: "01", title: "WhatsApp automation", description: "Customer enquiries, product discovery, order capture and staff handover—using your business number." },
  { number: "02", title: "Workflow automation", description: "Connect everyday tools and reduce repetitive admin with practical, dependable workflows." },
  { number: "03", title: "Quality engineering", description: "Web, mobile and API test automation that helps software teams ship with confidence." },
];

function App() {
  const [menuOpen, setMenuOpen] = useState(false);
  const whatsappNumber = import.meta.env.VITE_PUBLIC_WHATSAPP_NUMBER?.replace(/\\D/g, "");
  const contactEmail = import.meta.env.VITE_PUBLIC_CONTACT_EMAIL;
  const whatsappUrl = whatsappNumber ? `https://wa.me/${whatsappNumber}` : undefined;

  return (
    <main id="home">
      <header className="site-header">
        <a className="brand" href="#home" aria-label="JasiriHub home"><img src="/JasiriHub/jasirihub-logo.svg" alt="JasiriHub" /></a>
        <button className="menu-toggle" aria-label="Toggle navigation" aria-expanded={menuOpen} onClick={() => setMenuOpen(!menuOpen)}>{menuOpen ? "✕" : "☰"}</button>
        <nav className={menuOpen ? "nav-links is-open" : "nav-links"} aria-label="Main navigation">
          <a href="#solutions" onClick={() => setMenuOpen(false)}>Solutions</a>
          <a href="#services" onClick={() => setMenuOpen(false)}>What we do</a>
          <a href="#approach" onClick={() => setMenuOpen(false)}>Our approach</a>
          <a className="nav-cta" href="#contact" onClick={() => setMenuOpen(false)}>Let’s talk <span>↗</span></a>
        </nav>
      </header>

      <section className="hero">
        <div className="hero-copy">
          <div className="eyebrow"><span className="eyebrow-dot" /> SMARTER WORK STARTS HERE</div>
          <h1>Make room for the work that <em>grows</em> your business.</h1>
          <p className="hero-lead">We turn repetitive tasks and customer conversations into simple, reliable workflows—so you can spend less time chasing details and more time moving forward.</p>
          <div className="hero-actions">
            <a className="button button-primary" href="#contact">Let’s build something <span>↗</span></a>
            <a className="quiet-link" href="#solutions">Explore retail automation <span>↓</span></a>
          </div>
          <div className="hero-proof"><span className="proof-icon">✓</span> Practical solutions. Clear business rules. People in control.</div>
        </div>
        <div className="hero-art" aria-label="Illustration of connected business workflows">
          <div className="art-orbit orbit-one" /><div className="art-orbit orbit-two" />
          <div className="art-card card-message"><span className="mini-icon">✳</span><div><b>New customer enquiry</b><small>“Do you have this in medium?”</small></div><span className="status-dot" /></div>
          <div className="art-flow"><span /><span /><span /></div>
          <div className="art-core"><img src="/JasiriHub/jasirihub-logo.svg" alt="" /><strong>Business, in sync.</strong><small>Conversations → action</small></div>
          <div className="art-card card-order"><span className="order-check">✓</span><div><b>Order organised</b><small>Ready for your team</small></div></div>
          <div className="art-tag"><span>↗</span> More time to grow</div>
          <div className="art-spark spark-a">✳</div><div className="art-spark spark-b">✳</div>
        </div>
        <div className="hero-bottom"><span>BUILT FOR AMBITIOUS TEAMS</span><span className="bottom-line" /><span>PEOPLE FIRST. AUTOMATION THAT WORKS.</span></div>
      </section>

      <section className="intro-band">
        <p>THE JASIRIHUB IDEA</p>
        <h2>Technology should make running a business feel <span>lighter.</span></h2>
        <div className="intro-copy">We design useful automations around the way your business already works—starting small, solving real problems and improving as you grow.</div>
      </section>

      <section className="section solution-section" id="solutions">
        <div className="section-topline"><span>01 / OUR FIRST SOLUTION</span><span>RETAIL & CLOTHING</span></div>
        <div className="section-heading">
          <div><p className="eyebrow">SELL MORE. MISS LESS.</p><h2>Every customer message deserves a clear next step.</h2></div>
          <p>Give shoppers a smoother WhatsApp experience while your team stays in control of products, pricing and fulfilment.</p>
        </div>
        <div className="capability-grid">
          {capabilities.map(item => <article className="capability" key={item.number}><span className="item-number">{item.number}</span><div><h3>{item.title}</h3><p>{item.description}</p></div><span className="item-arrow">↗</span></article>)}
        </div>
        <div className="note-strip"><span className="note-symbol">✳</span><p>Prices, stock and order totals follow your business rules—not AI guesses. Your staff can take over whenever needed.</p></div>
      </section>

      <section className="section services-section" id="services">
        <div className="section-topline"><span>02 / WHAT WE DO</span><span>THOUGHTFUL TECHNOLOGY</span></div>
        <div className="section-heading"><div><p className="eyebrow">SOLUTIONS THAT FIT</p><h2>Less busywork.<br /><em>More momentum.</em></h2></div><p>From customer-facing automation to dependable software testing, we make technology useful, understandable and measurable.</p></div>
        <div className="service-grid">{services.map(item => <article className="service-card" key={item.number}><span className="service-number">{item.number}</span><div className="service-icon">{item.number === "01" ? "↗" : item.number === "02" ? "⌘" : "✓"}</div><h3>{item.title}</h3><p>{item.description}</p><a href="#contact" aria-label={`Discuss ${item.title}`}>Explore service <span>↗</span></a></article>)}</div>
      </section>

      <section className="approach-section" id="approach">
        <div className="approach-inner"><div className="approach-heading"><p className="eyebrow">03 / OUR APPROACH</p><h2>Start with the problem.<br /><em>Build what matters.</em></h2><p>No complicated transformation projects. Just thoughtful improvements that earn their place in your business.</p></div>
        <ol className="process-list"><li><span>01</span><div><h3>Listen & understand</h3><p>We map your workflow, tools and the friction slowing your team down.</p></div></li><li><span>02</span><div><h3>Build & validate</h3><p>We create a focused solution and test it against real business rules.</p></div></li><li><span>03</span><div><h3>Learn & improve</h3><p>We review what works with your team and keep making it better.</p></div></li></ol></div>
      </section>

      <section className="contact-section" id="contact"><div className="contact-orb" /><p className="eyebrow">HAVE A WORKFLOW IN MIND?</p><h2>Let’s make your next workday <em>easier.</em></h2><p>Tell us what is taking too much time. We’ll help you find a smarter way to do it.</p><div className="contact-actions">{whatsappUrl && <a className="button button-light" href={whatsappUrl} target="_blank" rel="noreferrer">Start a WhatsApp conversation <span>↗</span></a>}{contactEmail && <a className="contact-email" href={`mailto:${contactEmail}`}>{contactEmail}</a>}{!whatsappUrl && !contactEmail && <span className="contact-pending">Contact details are being configured.</span>}</div></section>
      <footer><a className="footer-brand" href="#home"><img src="/JasiriHub/jasirihub-logo.svg" alt="JasiriHub" /></a><p>Automate the busywork. Grow your business.</p><small>© {new Date().getFullYear()} JasiriHub. All rights reserved.</small></footer>
    </main>
  );
}
export default App;