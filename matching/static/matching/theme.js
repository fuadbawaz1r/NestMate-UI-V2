(function () {
    const STORAGE_KEY = 'nestmate-theme';
    const DURATION_MS = 700;
    const EASING = 'cubic-bezier(0.22, 1, 0.36, 1)';
    let isTransitioning = false;

    function getCurrentTheme() {
        return document.documentElement.classList.contains('dark') ? 'dark' : 'light';
    }

    function applyThemeClass(theme) {
        const root = document.documentElement;
        if (theme === 'dark') {
            root.classList.add('dark');
        } else {
            root.classList.remove('dark');
        }
        root.dataset.theme = theme;
        try {
            localStorage.setItem(STORAGE_KEY, theme);
        } catch (e) {
            // Ignore storage restrictions
        }
        syncToggleButtonAria(theme);
    }

    function syncToggleButtonAria(theme) {
        const btn = document.getElementById('theme-toggle-btn');
        if (!btn) return;
        const isDark = theme === 'dark';
        btn.setAttribute('aria-pressed', String(isDark));
        const label = isDark
            ? (btn.dataset.labelLight || 'Switch to Light Mode')
            : (btn.dataset.labelDark || 'Switch to Dark Mode');
        btn.setAttribute('aria-label', label);
        btn.setAttribute('title', label);
    }

    function computeOrigin(triggerEl) {
        if (!triggerEl) {
            return {
                x: window.innerWidth - 32,
                y: 32,
                endRadius: Math.hypot(window.innerWidth, window.innerHeight),
            };
        }
        const rect = triggerEl.getBoundingClientRect();
        const x = rect.left + rect.width / 2;
        const y = rect.top + rect.height / 2;
        const endRadius = Math.hypot(
            Math.max(x, window.innerWidth - x),
            Math.max(y, window.innerHeight - y)
        );
        return { x, y, endRadius };
    }

    function runFallbackReveal(nextTheme, x, y, endRadius) {
        isTransitioning = true;
        const overlay = document.createElement('div');
        overlay.className = 'theme-reveal-fallback';
        overlay.style.backgroundColor = nextTheme === 'dark' ? '#101010' : '#FCFCFC';
        overlay.style.clipPath = `circle(0px at ${x}px ${y}px)`;
        document.body.appendChild(overlay);

        const expand = overlay.animate(
            [
                { clipPath: `circle(0px at ${x}px ${y}px)` },
                { clipPath: `circle(${endRadius}px at ${x}px ${y}px)` },
            ],
            {
                duration: DURATION_MS,
                easing: EASING,
                fill: 'forwards',
            }
        );

        expand.onfinish = function () {
            document.documentElement.classList.add('theme-transitioning');
            applyThemeClass(nextTheme);
            requestAnimationFrame(function () {
                document.documentElement.classList.remove('theme-transitioning');
                const fadeOut = overlay.animate(
                    [{ opacity: 1 }, { opacity: 0 }],
                    { duration: 180, easing: 'ease-out', fill: 'forwards' }
                );
                fadeOut.onfinish = function () {
                    overlay.remove();
                    isTransitioning = false;
                };
            });
        };
    }

    function toggleThemeWithCircularReveal(triggerEl) {
        if (isTransitioning) return;

        const currentTheme = getCurrentTheme();
        const nextTheme = currentTheme === 'dark' ? 'light' : 'dark';

        const prefersReducedMotion =
            window.matchMedia &&
            window.matchMedia('(prefers-reduced-motion: reduce)').matches;

        if (prefersReducedMotion) {
            applyThemeClass(nextTheme);
            return;
        }

        const { x, y, endRadius } = computeOrigin(triggerEl);

        if (typeof document.startViewTransition !== 'function') {
            runFallbackReveal(nextTheme, x, y, endRadius);
            return;
        }

        isTransitioning = true;
        const root = document.documentElement;
        const directionClass = nextTheme === 'dark' ? 'theme-to-dark' : 'theme-to-light';
        root.classList.add('theme-transitioning', directionClass);

        const transition = document.startViewTransition(function () {
            applyThemeClass(nextTheme);
        });

        transition.ready
            .then(function () {
                const clipFrom = `circle(0px at ${x}px ${y}px)`;
                const clipTo = `circle(${endRadius}px at ${x}px ${y}px)`;

                if (nextTheme === 'dark') {
                    // Light -> Dark: new dark theme expands smoothly from toggle button
                    root.animate(
                        { clipPath: [clipFrom, clipTo] },
                        {
                            duration: DURATION_MS,
                            easing: EASING,
                            fill: 'both',
                            pseudoElement: '::view-transition-new(root)',
                        }
                    );
                } else {
                    // Dark -> Light: old dark theme contracts back into toggle button, revealing light
                    root.animate(
                        { clipPath: [clipTo, clipFrom] },
                        {
                            duration: DURATION_MS,
                            easing: EASING,
                            fill: 'both',
                            pseudoElement: '::view-transition-old(root)',
                        }
                    );
                }
            })
            .catch(function () {
                // Fallback if view transition aborts
            });

        transition.finished.finally(function () {
            root.classList.remove('theme-transitioning', 'theme-to-dark', 'theme-to-light');
            isTransitioning = false;
        });
    }

    document.addEventListener('DOMContentLoaded', function () {
        syncToggleButtonAria(getCurrentTheme());
        const btn = document.getElementById('theme-toggle-btn');
        if (btn) {
            btn.addEventListener('click', function () {
                toggleThemeWithCircularReveal(btn);
            });
        }
    });
})();
