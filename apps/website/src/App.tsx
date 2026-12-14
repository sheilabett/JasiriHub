const capabilities = [
  {
    number: "01",
    title: "Answer product questions",
    description:
      "Help shoppers ask about styles, sizes, colours, availability and store policies through WhatsApp.",
  },
  {
    number: "02",
    title: "Capture order details",
    description:
      "Turn a product conversation into a clear order request, with the customer confirming details before the shop acts.",
  },
  {
    number: "03",
    title: "Keep the shop informed",
    description:
      "Notify the owner or assigned staff when an order needs attention, with a human taking over whenever necessary.",
  },
];

const services = [
  {
    title: "WhatsApp business automation",
    description:
      "Customer enquiries, product discovery, order capture and staff handover using the business's own WhatsApp number.",
  },
  {
    title: "Workflow automation",
    description:
      "Reduce repetitive admin with practical workflows for follow-ups, notifications and day-to-day operations.",
  },
  {
    title: "Quality engineering",
    description:
      "API, web and mobile test automation that helps software teams release with confidence.",
  },
];

function App() {
  const whatsappNumber = import.meta.env.VITE_PUBLIC_WHATSAPP_NUMBER?.replace(/\D/g, "");
  const contactEmail = import.meta.env.VITE_PUBLIC_CONTACT_EMAIL;
  const whatsappUrl = whatsappNumber ? `https://wa.me/${whatsappNumber}` : undefined;

  return (
    <main>
      <nav aria-label="Main navigation">
        <a className="brand" href="#home" aria-label="JasiriHub home">
          Jasiri<span>Hub</span>
        </a>
        <div className="nav-links">
          <a href="#solutions">Solutions</a>
          <a href="#services">Services</a>
          <a href="#how-it-works">How it works</a>
          <a href="#contact">Contact</a>
        </div>
      </nav>

      <section className="hero" id="home">
        <p className="eyebrow">PRACTICAL AUTOMATION FOR GROWING BUSINESSES</p>
        <h1>
          Turn customer conversations into <span>business actions.</span>
        </h1>
        <p className="lead">
          JasiriHub helps businesses respond to customers, capture requests and
          reduce repetitive work with thoughtful, reliable automation.
        </p>
        <div className="hero-actions">
          <a className="button button-primary" href="#contact">
            Discuss an automation project
          </a>
          <a className="text-link" href="#solutions">
            Explore the retail solution <span aria-hidden="true">→</span>
          </a>
        </div>
        <div className="hero-footnote">
          Built around your business workflow. Your customer relationships stay yours.
        </div>
      </section>

      <section className="solution-section" id="solutions">
        <div className="section-heading">
          <p className="eyebrow">FIRST SOLUTION · RETAIL</p>
          <h2>Make it easier to serve shoppers on WhatsApp.</h2>
          <p>
            A clothing shop can connect its own WhatsApp Business number and use
            JasiriHub to handle routine enquiries and organise incoming orders.
          </p>
        </div>
        <div className="capability-list">
          {capabilities.map((item) => (
            <article className="capability" key={item.number}>
              <span className="capability-number">{item.number}</span>
              <div>
                <h3>{item.title}</h3>
                <p>{item.description}</p>
              </div>
            </article>
          ))}
        </div>
        <p className="fine-print">
          Product prices, availability and order totals are checked by business
          rules—not invented by an AI assistant. Staff can take over a conversation.
        </p>
      </section>

      <section id="services">
        <div className="section-heading">
          <p className="eyebrow">WHAT WE BUILD</p>
          <h2>Technology that moves everyday work forward.</h2>
        </div>
        <div className="service-grid">
          {services.map((service) => (
            <article className="service-card" key={service.title}>
              <div className="card-mark" aria-hidden="true">✳</div>
              <h3>{service.title}</h3>
              <p>{service.description}</p>
            </article>
          ))}
        </div>
      </section>

      <section className="process-section" id="how-it-works">
        <div className="section-heading">
          <p className="eyebrow">HOW WE WORK</p>
          <h2>Start with a real business problem.</h2>
        </div>
        <ol className="process-list">
          <li>
            <span className="step-label">STEP 01</span>
            <h3>Understand</h3>
            <p>Map the customer journey, current tools and business rules.</p>
          </li>
          <li>
            <span className="step-label">STEP 02</span>
            <h3>Build and test</h3>
            <p>Deliver a focused workflow with clear safeguards and measurable outcomes.</p>
          </li>
          <li>
            <span className="step-label">STEP 03</span>
            <h3>Improve</h3>
            <p>Review real usage with your team and improve what matters.</p>
          </li>
        </ol>
      </section>

      <section className="contact-section" id="contact">
        <p className="eyebrow">LET'S TALK</p>
        <h2>What would you like to make easier?</h2>
        <p>
          Tell us about the customer enquiries or repetitive tasks taking time
          away from running your business.
        </p>
        <div className="contact-actions">
          {whatsappUrl && (
            <a className="button button-light" href={whatsappUrl} target="_blank" rel="noreferrer">
              Chat with JasiriHub on WhatsApp
            </a>
          )}
          {contactEmail && (
            <a className="contact-email" href={`mailto:${contactEmail}`}>
              {contactEmail}
            </a>
          )}
          {!whatsappUrl && !contactEmail && (
            <p className="contact-pending">
              Contact channels are being configured. Please check back soon.
            </p>
          )}
        </div>
      </section>

      <footer>
        <a className="brand footer-brand" href="#home">Jasiri<span>Hub</span></a>
        <p>Automate the busywork. Grow your business.</p>
        <small>© {new Date().getFullYear()} JasiriHub. All rights reserved.</small>
      </footer>
    </main>
  );
}

export default App;