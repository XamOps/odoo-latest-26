/**
 * Front-end behaviour of the Xammer theme, ported from the React components of
 * xammer.com (Navbar, ThemeContext, useInView, AnimatedCounter, FAQ widgets,
 * ServiceTestimonials, WaveCyberBg). Each block below names its React source.
 */
import { Interaction } from "@web/public/interaction";
import { registry } from "@web/core/registry";

const interactions = registry.category("public.interactions");
const THEME_KEY = "xammer-theme";

const prefersReducedMotion = () =>
    window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/** Runs `onVisible(el)` once, when `el` reaches `threshold` visibility. */
function observeOnce(interaction, elements, threshold, onVisible) {
    if (!elements.length) {
        return;
    }
    if (!("IntersectionObserver" in window) || prefersReducedMotion()) {
        elements.forEach(onVisible);
        return;
    }
    const observer = new IntersectionObserver(
        (entries) => {
            for (const entry of entries) {
                if (entry.isIntersecting) {
                    observer.unobserve(entry.target);
                    onVisible(entry.target);
                }
            }
        },
        { threshold }
    );
    elements.forEach((el) => observer.observe(el));
    interaction.registerCleanup(() => observer.disconnect());
}

/* Navbar.jsx + ThemeContext.jsx ------------------------------------------ */
export class XammerHeader extends Interaction {
    static selector = "#xm-header";

    start() {
        this.nav = this.el.querySelector(".xm-navbar");
        this.hamburger = this.el.querySelector(".navbar__hamburger");
        this.mobileMenu = this.el.querySelector(".navbar__mobile-menu");

        const onScroll = () => this.nav.classList.toggle("navbar--scrolled", window.scrollY > 20);
        this.addListener(window, "scroll", onScroll, { passive: true });
        onScroll();

        this.addListener(this.hamburger, "click", () => this.setMobileOpen(!this.mobileOpen));
        this.addListener(document, "mousedown", (ev) => {
            if (this.mobileOpen && !this.el.contains(ev.target)) {
                this.setMobileOpen(false);
            }
        });
        for (const accord of this.el.querySelectorAll(".navbar__mobile-accord")) {
            this.addListener(accord, "click", () => {
                const sub = accord.nextElementSibling;
                const open = !sub.classList.contains("navbar__mobile-sub--open");
                sub.classList.toggle("navbar__mobile-sub--open", open);
                const chevron = accord.querySelector("svg");
                if (chevron) {
                    chevron.style.transform = open ? "rotate(180deg)" : "none";
                    chevron.style.transition = "transform 0.2s";
                }
            });
        }
        for (const toggle of this.el.querySelectorAll(".theme-toggle")) {
            this.addListener(toggle, "click", () => this.toggleTheme());
        }
        this.mobileOpen = false;
        this.syncThemeLabels();
    }

    setMobileOpen(open) {
        this.mobileOpen = open;
        this.hamburger.classList.toggle("navbar__hamburger--open", open);
        this.hamburger.setAttribute("aria-expanded", String(open));
        this.hamburger.setAttribute("aria-label", open ? "Close menu" : "Open menu");
        this.mobileMenu.classList.toggle("navbar__mobile-menu--open", open);
        this.mobileMenu.setAttribute("aria-hidden", String(!open));
        if (!open) {
            for (const sub of this.el.querySelectorAll(".navbar__mobile-sub--open")) {
                sub.classList.remove("navbar__mobile-sub--open");
                const chevron = sub.previousElementSibling.querySelector("svg");
                if (chevron) {
                    chevron.style.transform = "none";
                }
            }
        }
    }

    toggleTheme() {
        const next = document.documentElement.getAttribute("data-theme") === "light" ? "dark" : "light";
        document.documentElement.setAttribute("data-theme", next);
        try {
            localStorage.setItem(THEME_KEY, next);
        } catch {
            // Storage can be disabled; the choice then lasts for this page only.
        }
        this.syncThemeLabels();
    }

    syncThemeLabels() {
        const dark = document.documentElement.getAttribute("data-theme") !== "light";
        const desktop = this.el.querySelector(".theme-toggle:not(.navbar__mobile-theme)");
        if (desktop) {
            desktop.setAttribute("aria-label", dark ? "Switch to light mode" : "Switch to dark mode");
            desktop.setAttribute("title", dark ? "Light mode" : "Dark mode");
        }
    }
}
interactions.add("theme_xammer.header", XammerHeader);

/* useInView-driven "visible" classes ------------------------------------- */
// [section selector, class added to the section, threshold, reveal children]
const VISIBLE_SECTIONS = [
    [".usp", "usp--visible", 0.2, false],
    [".sp-benefits", "sp-benefits--visible", 0.1, false],
    [".sp-solutions", "sp-solutions--visible", 0.08, false],
    [".sp-process", "sp-process--visible", 0.15, false],
    [".sp-testimonials", "sp-testimonials--visible", 0.15, false],
    // CaseStudiesSection.jsx / CaseStudiesPage.jsx: one observer per section
    // reveals every `.reveal` child at once.
    [".case-studies", null, 0.1, true],
    [".cs-listing", null, 0.08, true],
];

export class XammerReveal extends Interaction {
    static selector = "#wrap";

    start() {
        const grouped = new Set();
        for (const [selector, cls, threshold, revealChildren] of VISIBLE_SECTIONS) {
            const sections = [...this.el.querySelectorAll(selector)];
            if (revealChildren) {
                sections.forEach((s) => s.querySelectorAll(".reveal").forEach((r) => grouped.add(r)));
            }
            observeOnce(this, sections, threshold, (section) => {
                if (cls) {
                    section.classList.add(cls);
                }
                if (revealChildren) {
                    section.querySelectorAll(".reveal").forEach((r) => r.classList.add("reveal--visible"));
                }
            });
        }
        // CaseStudyDetailPage.jsx: each Reveal block has its own observer.
        const single = [...this.el.querySelectorAll(".reveal")].filter((r) => !grouped.has(r));
        observeOnce(this, single, 0.1, (el) => el.classList.add("reveal--visible"));
    }
}
interactions.add("theme_xammer.reveal", XammerReveal);

/* AnimatedCounter.jsx ---------------------------------------------------- */
// [counter selector, base duration (ms), extra duration per index (ms)]
const COUNTERS = [
    [".statsbar__value > span", 1600, 150],
    [".usp__counter > span", 1800, 200],
    [".sp-hero__stat-num > span", 1600, 200],
    [".about-stats__num > span", 1600, 150],
];
const easeOutCubic = (t) => 1 - Math.pow(1 - t, 3);

export class XammerCounters extends Interaction {
    static selector = "#wrap";

    start() {
        for (const [selector, base, step] of COUNTERS) {
            const els = [...this.el.querySelectorAll(selector)];
            els.forEach((el, i) => {
                const match = el.textContent.match(/^(.*?)(\d+(?:\.\d+)?)(.*)$/s);
                if (!match) {
                    return;
                }
                const [, prefix, number, suffix] = match;
                el.dataset.xmCounter = JSON.stringify({
                    prefix,
                    suffix,
                    to: parseFloat(number),
                    decimals: (number.split(".")[1] || "").length,
                    duration: base + i * step,
                });
            });
            observeOnce(this, els, 0.4, (el) => this.animate(el));
        }
    }

    animate(el) {
        if (!el.dataset.xmCounter || prefersReducedMotion()) {
            return;
        }
        const { prefix, suffix, to, decimals, duration } = JSON.parse(el.dataset.xmCounter);
        const render = (value) => (el.textContent = `${prefix}${value.toFixed(decimals)}${suffix}`);
        const start = performance.now();
        const tick = (now) => {
            const p = Math.min((now - start) / duration, 1);
            render(p < 1 ? easeOutCubic(p) * to : to);
            if (p < 1 && !this.isDestroyed) {
                requestAnimationFrame(tick);
            }
        };
        render(0);
        requestAnimationFrame(tick);
        this.registerCleanup(() => render(to));
    }
}
interactions.add("theme_xammer.counters", XammerCounters);

/* FAQAccordion.jsx (first item open, one open at a time) ----------------- */
export class XammerFaqList extends Interaction {
    static selector = ".faq-list";

    start() {
        const items = [...this.el.querySelectorAll(".faq-item")];
        for (const item of items) {
            const button = item.querySelector(".faq-item__question");
            this.addListener(button, "click", () => {
                const open = !item.classList.contains("faq-item--open");
                for (const other of items) {
                    other.classList.remove("faq-item--open");
                    other.querySelector(".faq-item__question").setAttribute("aria-expanded", "false");
                }
                item.classList.toggle("faq-item--open", open);
                button.setAttribute("aria-expanded", String(open));
            });
        }
    }
}
interactions.add("theme_xammer.faq_list", XammerFaqList);

/* ServiceFAQ.jsx (all closed, one open at a time) ------------------------ */
export class XammerServiceFaq extends Interaction {
    static selector = ".sp-faq__list";

    start() {
        const items = [...this.el.querySelectorAll(".sp-faq__item")];
        const setOpen = (item, open) => {
            item.classList.toggle("sp-faq__item--open", open);
            item.querySelector(".sp-faq__question").setAttribute("aria-expanded", String(open));
            item.querySelector(".sp-faq__chevron").classList.toggle("sp-faq__chevron--open", open);
            item.querySelector(".sp-faq__answer").style.maxHeight = open ? "600px" : "0";
        };
        for (const item of items) {
            this.addListener(item.querySelector(".sp-faq__question"), "click", () => {
                const open = !item.classList.contains("sp-faq__item--open");
                items.forEach((other) => setOpen(other, false));
                setOpen(item, open);
            });
        }
    }
}
interactions.add("theme_xammer.service_faq", XammerServiceFaq);

/* ContactPage.jsx "Quick Answers" ---------------------------------------- */
export class XammerContactFaq extends Interaction {
    static selector = ".contact__faq";

    start() {
        const items = [...this.el.querySelectorAll(".contact__faq-item")];
        const setOpen = (item, open) => {
            item.classList.toggle("contact__faq-item--open", open);
            item.querySelector(".contact__faq-q").setAttribute("aria-expanded", String(open));
            item.querySelector(".contact__faq-arrow").textContent = open ? "\u2212" : "+";
            item.querySelector(".contact__faq-a").hidden = !open;
        };
        for (const item of items) {
            this.addListener(item.querySelector(".contact__faq-q"), "click", () => {
                const open = !item.classList.contains("contact__faq-item--open");
                items.forEach((other) => setOpen(other, false));
                setOpen(item, open);
            });
        }
    }
}
interactions.add("theme_xammer.contact_faq", XammerContactFaq);

/* ServiceTestimonials.jsx: rotate every 5 s, dots select a review --------- */
export class XammerTestimonials extends Interaction {
    static selector = ".sp-testimonials";

    start() {
        this.cards = [...this.el.querySelectorAll(".sp-testimonials__card")];
        this.dots = [...this.el.querySelectorAll(".sp-testimonials__dot")];
        if (this.cards.length < 2) {
            return;
        }
        this.active = Math.max(0, this.cards.findIndex((c) => c.classList.contains("sp-testimonials__card--active")));
        this.dots.forEach((dot, i) =>
            this.addListener(dot, "click", () => {
                this.show(i);
                this.restart();
            })
        );
        this.restart();
        this.registerCleanup(() => clearInterval(this.timer));
    }

    restart() {
        clearInterval(this.timer);
        this.timer = setInterval(() => this.show((this.active + 1) % this.cards.length), 5000);
    }

    show(index) {
        this.active = index;
        this.cards.forEach((card, i) => {
            card.classList.toggle("sp-testimonials__card--active", i === index);
            card.setAttribute("aria-hidden", String(i !== index));
        });
        this.dots.forEach((dot, i) => dot.classList.toggle("sp-testimonials__dot--active", i === index));
    }
}
interactions.add("theme_xammer.testimonials", XammerTestimonials);

/* WaveCyberBg.jsx: matrix-rain canvas behind the home hero ---------------- */
const CYBER_CHARS = "01ABCDEF01010110λΩΣ∇⊕⊗><{}[]#$01101001ABCDEF01⌘⌥⌃§";
const FS = 13;

export class XammerHeroCanvas extends Interaction {
    static selector = ".hero canvas";

    start() {
        if (prefersReducedMotion()) {
            return;
        }
        const canvas = this.el;
        const ctx = canvas.getContext("2d");
        let cols = 0;
        let drops = [];
        const init = () => {
            canvas.width = canvas.offsetWidth;
            canvas.height = canvas.offsetHeight;
            const newCols = Math.floor(canvas.width / FS);
            drops = Array.from({ length: newCols }, (_, i) =>
                drops[i] !== undefined ? drops[i] : Math.random() * -(canvas.height / FS)
            );
            cols = newCols;
        };
        init();
        let raf;
        const tick = () => {
            const { width, height } = canvas;
            const t = Date.now() / 1000;
            ctx.fillStyle = "rgba(13,17,23,0.065)";
            ctx.fillRect(0, 0, width, height);
            ctx.font = `${FS}px "JetBrains Mono","Courier New",monospace`;
            for (let i = 0; i < cols; i++) {
                const char = CYBER_CHARS[Math.floor(Math.random() * CYBER_CHARS.length)];
                const x = i * FS;
                const y = drops[i] * FS;
                const wave = 0.5 + 0.5 * Math.sin(t * 0.75 + i * 0.22);
                const relY = Math.max(0, Math.min(1, y / height));
                const alpha = wave * 0.19;
                if (relY < 0.3) {
                    ctx.fillStyle = `rgba(102,252,241,${alpha * 1.1})`;
                } else if (relY < 0.65) {
                    ctx.fillStyle = `rgba(88,166,255,${alpha * 0.9})`;
                } else {
                    ctx.fillStyle = `rgba(187,134,252,${alpha * 0.65})`;
                }
                ctx.fillText(char, x, y);
                drops[i] += 0.38;
                if (y > height && Math.random() > 0.974) {
                    drops[i] = Math.random() * -((height / FS) * 0.5);
                }
            }
            raf = requestAnimationFrame(tick);
        };
        raf = requestAnimationFrame(tick);
        const ro = new ResizeObserver(init);
        ro.observe(canvas);
        this.registerCleanup(() => {
            cancelAnimationFrame(raf);
            ro.disconnect();
        });
    }
}
interactions.add("theme_xammer.hero_canvas", XammerHeroCanvas);

/* Contact and newsletter forms: visual only in Phase 1 -------------------- */
// Nothing is sent and no success message is shown. The contact form tells the
// visitor how to reach the team instead; the newsletter form keeps the React
// behaviour (submit does nothing).
export class XammerVisualForm extends Interaction {
    static selector = "form[data-xm-visual-form]";

    start() {
        this.addListener(this.el, "submit", (ev) => {
            ev.preventDefault();
            const notice = this.el.querySelector(".xm-form-notice");
            if (notice) {
                notice.hidden = false;
            }
        });
    }
}
interactions.add("theme_xammer.visual_form", XammerVisualForm);
