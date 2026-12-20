/*
 * ZERO Messenger
 * Version 0.20 — Aurora
 * Theme Studio
 */

(() => {
    "use strict";

    const Z = window.ZERO;

    if (!Z) return;

    const {
        $,
        $$,
        state,
        create,
        clear,
        text,
        listen,
        value,
        setValue,
        checked,
        setChecked,
        visible,
        get,
        put,
        toast,
        reportError,
        safeColor,
        clamp,
        openDialog,
        closeDialog
    } = Z;

    const Themes = Z.themes = {};

    // =========================================================
    // 01. DEFAULT THEME
    // =========================================================

    const defaults = {
        a1: "#a78bfa",
        a2: "#7954ce",

        tx: "#f4f0ff",
        mtx: "#ffffff",

        other: "#30283e",

        bg1: "#17131f",
        bg2: "#241a32",

        bar: "#211b2d",

        side1: "#211b2b",
        side2: "#191520",

        voiceIn: "#b79eda",
        voiceOut: "#eadfff",

        surface: "#211b2b",
        panel: "#2b2338",

        input: "#30273e",
        menu: "#2b2338",

        line: "#443653",
        icon: "#c5b5df",

        statusOn: "#62dfa0",
        statusOff: "#a69bbd",

        reply: "#d0b3ff",

        bubOp: 1,

        angle: 135,
        dim: 0.35,

        radius: 19,

        msgWidth: 82,

        fontScale: 1,

        surfaceOpacity: 1,

        bgBlur: 0,

        bgMode: "gradient",
        sideMode: "gradient",

        barOn: true,
        sideAttach: true,

        animations: true,

        img: "",
        sideImg: ""
    };

    const colorControls = [
        ["a1", "Основной акцент"],
        ["a2", "Второй акцент"],

        ["tx", "Основной текст"],
        ["mtx", "Текст исходящих сообщений"],

        ["other", "Входящие сообщения"],

        ["bg1", "Первый цвет фона"],
        ["bg2", "Второй цвет фона"],

        ["bar", "Верхняя панель"],

        ["side1", "Боковая панель — начало"],
        ["side2", "Боковая панель — конец"],

        ["voiceIn", "Входящие голосовые"],
        ["voiceOut", "Исходящие голосовые"],

        ["surface", "Основные поверхности"],
        ["panel", "Дополнительные панели"],

        ["input", "Поле ввода"],
        ["menu", "Контекстные меню"],

        ["line", "Линии и границы"],
        ["icon", "Цвет иконок"],

        ["statusOn", "Статус онлайн"],
        ["statusOff", "Статус офлайн"],

        ["reply", "Цитаты и ответы"]
    ];

    const rangeControls = [
        {
            key: "bubOp",
            name: "Прозрачность сообщений",
            min: 0.3,
            max: 1,
            step: 0.01,
            percent: true
        },
        {
            key: "angle",
            name: "Угол градиента",
            min: 0,
            max: 360,
            step: 1,
            unit: "°"
        },
        {
            key: "dim",
            name: "Затемнение фона",
            min: 0,
            max: 0.8,
            step: 0.01,
            percent: true
        },
        {
            key: "radius",
            name: "Скругление сообщений",
            min: 10,
            max: 30,
            step: 1,
            unit: " px"
        },
        {
            key: "msgWidth",
            name: "Максимальная ширина сообщений",
            min: 65,
            max: 96,
            step: 1,
            unit: "%"
        },
        {
            key: "fontScale",
            name: "Размер текста",
            min: 0.85,
            max: 1.2,
            step: 0.01,
            percent: true
        },
        {
            key: "surfaceOpacity",
            name: "Прозрачность панелей",
            min: 0.65,
            max: 1,
            step: 0.01,
            percent: true
        },
        {
            key: "bgBlur",
            name: "Размытие фона",
            min: 0,
            max: 24,
            step: 1,
            unit: " px"
        }
    ];

    // =========================================================
    // 02. BUILT-IN THEMES
    // =========================================================

    const presets = [
        {
            name: "Aurora",
            theme: { ...defaults }
        },

        {
            name: "Midnight",
            theme: {
                ...defaults,

                a1: "#8b85ff",
                a2: "#5348ca",

                bg1: "#090b17",
                bg2: "#15152c",

                other: "#20233b",

                bar: "#111425",

                side1: "#15172a",
                side2: "#0e1020",

                surface: "#131629",
                panel: "#1e2238",

                input: "#252942",
                menu: "#1a1e33",

                line: "#363b59",

                reply: "#aba9ff"
            }
        },

        {
            name: "Amethyst",
            theme: {
                ...defaults,

                a1: "#c084fc",
                a2: "#9333ea",

                bg1: "#180d23",
                bg2: "#321646",

                bar: "#281436",

                other: "#412456",

                side1: "#2d163d",
                side2: "#1b1029",

                surface: "#271633",
                panel: "#3a2150",

                input: "#3b2451",
                menu: "#351e47",

                line: "#56336d",

                icon: "#dfb9ff",

                reply: "#e2bcff"
            }
        },

        {
            name: "Ocean",
            theme: {
                ...defaults,

                a1: "#56c6ff",
                a2: "#2776db",

                bg1: "#0a1624",
                bg2: "#102e46",

                other: "#1a354a",

                bar: "#11283b",

                side1: "#112739",
                side2: "#0b1c2c",

                surface: "#102435",
                panel: "#17364b",

                input: "#1d3c51",
                menu: "#153249",

                line: "#2f5268",

                voiceIn: "#8fd7ff",
                voiceOut: "#d8f1ff",

                reply: "#8edbff"
            }
        },

        {
            name: "Emerald",
            theme: {
                ...defaults,

                a1: "#41ce9c",
                a2: "#128b70",

                bg1: "#0a1918",
                bg2: "#12332d",

                other: "#1c3c36",

                bar: "#122b27",

                side1: "#142f2a",
                side2: "#0d211e",

                surface: "#112a26",
                panel: "#193b35",

                input: "#21443e",
                menu: "#18372f",

                line: "#30584d",

                voiceIn: "#7bdcb8",

                reply: "#7ce5be"
            }
        },

        {
            name: "Rose",
            theme: {
                ...defaults,

                a1: "#f38cbf",
                a2: "#bc4c8b",

                bg1: "#22141e",
                bg2: "#3a1c32",

                other: "#43283d",

                bar: "#301b2a",

                side1: "#301b2b",
                side2: "#21141f",

                surface: "#2b1927",
                panel: "#432439",

                input: "#432a40",
                menu: "#3c2336",

                line: "#60384e",

                reply: "#ffbbda"
            }
        },

        {
            name: "Sunset",
            theme: {
                ...defaults,

                a1: "#f6a366",
                a2: "#c75a64",

                bg1: "#21151c",
                bg2: "#402028",

                other: "#442e35",

                bar: "#301c25",

                side1: "#331e27",
                side2: "#22151c",

                surface: "#2d1b23",
                panel: "#432730",

                input: "#452d35",
                menu: "#3c252e",

                line: "#65414b",

                reply: "#ffba91"
            }
        },

        {
            name: "Graphite",
            theme: {
                ...defaults,

                a1: "#8992aa",
                a2: "#535e77",

                bg1: "#121318",
                bg2: "#1b1d24",

                other: "#2b2e38",

                bar: "#202229",

                side1: "#23252d",
                side2: "#17191e",

                surface: "#202229",
                panel: "#2b2e38",

                input: "#313440",
                menu: "#2b2d37",

                line: "#404450",

                icon: "#c3cad9",

                reply: "#c3cbea"
            }
        },

        {
            name: "Black OLED",
            theme: {
                ...defaults,

                a1: "#a78bfa",
                a2: "#6845ba",

                bg1: "#000000",
                bg2: "#000000",

                other: "#18181b",

                bar: "#08080b",

                side1: "#09090d",
                side2: "#000000",

                surface: "#09090d",
                panel: "#18181c",

                input: "#19191f",
                menu: "#15151b",

                line: "#292932",

                bgMode: "solid",
                sideMode: "solid"
            }
        },

        {
            name: "Nord",
            theme: {
                ...defaults,

                a1: "#88c0d0",
                a2: "#5e81ac",

                bg1: "#242a35",
                bg2: "#2e3440",

                other: "#434c5e",

                bar: "#303745",

                side1: "#343c4b",
                side2: "#282f3b",

                surface: "#303745",
                panel: "#3b4252",

                input: "#434c5e",
                menu: "#3b4252",

                line: "#4c566a",

                tx: "#eceff4",

                reply: "#8fbcbb"
            }
        },

        {
            name: "Lavender",
            theme: {
                ...defaults,

                a1: "#b39aff",
                a2: "#8466d4",

                bg1: "#221d31",
                bg2: "#332944",

                other: "#443853",

                bar: "#31283e",

                side1: "#332b42",
                side2: "#251e32",

                surface: "#30263e",
                panel: "#443653",

                input: "#483a59",
                menu: "#3d304e",

                line: "#59486c",

                reply: "#d6bcff",

                radius: 24
            }
        },

        {
            name: "Crimson",
            theme: {
                ...defaults,

                a1: "#ff7885",
                a2: "#bc344f",

                bg1: "#190f16",
                bg2: "#33131e",

                other: "#3f2430",

                bar: "#2a1520",

                side1: "#2d1722",
                side2: "#1b1018",

                surface: "#29151f",
                panel: "#3c202d",

                input: "#412534",
                menu: "#371b27",

                line: "#592c3c",

                reply: "#ff9faa"
            }
        }
    ];

    // =========================================================
    // 03. THEME STATE
    // =========================================================

    const studio = {
        initialized: false,

        started: false,

        revision: 0,

        data: {
            g: null,
            c: {},
            s: []
        },

        scope: "global",

        peerId: null,

        activePeerId: null,

        draft: { ...defaults },

        saving: false,

        generation: 0,

        imageGeneration: 0
    };

    Themes.state = studio;

    function copy(input) {
        if (typeof structuredClone === "function") {
            return structuredClone(input);
        }

        return JSON.parse(JSON.stringify(input));
    }

    function normalizeTheme(source) {
        const input =
            source && typeof source === "object"
                ? source
                : {};

        const result = { ...defaults };

        for (const [key] of colorControls) {
            result[key] = safeColor(
                input[key],
                defaults[key]
            );
        }

        for (const control of rangeControls) {
            const number = Number(input[control.key]);

            result[control.key] = Number.isFinite(number)
                ? clamp(
                    number,
                    control.min,
                    control.max
                )
                : defaults[control.key];
        }

        if ([
            "default",
            "solid",
            "gradient",
            "image"
        ].includes(input.bgMode)) {
            result.bgMode = input.bgMode;
        }

        if ([
            "default",
            "solid",
            "gradient"
        ].includes(input.sideMode)) {
            result.sideMode = input.sideMode;
        }

        for (const key of [
            "animations",
            "barOn",
            "sideAttach"
        ]) {
            result[key] = Z.bool(
                input[key],
                defaults[key]
            );
        }

        for (const key of ["img", "sideImg"]) {
            result[key] =
                Z.validImageData(input[key]) &&
                input[key].length <= 700000
                    ? input[key]
                    : "";
        }

        return result;
    }

    function normalizeData(input) {
        const data =
            typeof input === "string"
                ? Z.safeJSON(input, {})
                : input || {};

        const result = {
            g: data.g
                ? normalizeTheme(data.g)
                : null,

            c: {},

            s: []
        };

        if (data.c && typeof data.c === "object") {
            for (const [peerId, theme] of
                Object.entries(data.c).slice(0, 500)) {
                if (!/^\d+$/.test(peerId)) continue;

                result.c[peerId] = normalizeTheme(theme);
            }
        }

        if (Array.isArray(data.s)) {
            result.s = data.s.slice(0, 30).map(
                (item) => ({
                    id: String(
                        item.id || Z.clientId()
                    ).slice(0, 40),

                    n: String(
                        item.n || "Моя тема"
                    ).slice(0, 40),

                    t: normalizeTheme(item.t)
                })
            );
        }

        return result;
    }

    function currentTheme(peerId = null) {
        if (
            peerId &&
            studio.data.c[String(peerId)]
        ) {
            return normalizeTheme(
                studio.data.c[String(peerId)]
            );
        }

        return normalizeTheme(
            studio.data.g || defaults
        );
    }

    // =========================================================
    // 04. CSS VARIABLES AND LIVE THEME
    // =========================================================

    function backgroundStyle(theme) {
        if (theme.bgMode === "image" && theme.img) {
            return `url("${theme.img}")`;
        }

        if (theme.bgMode === "solid") {
            return theme.bg1;
        }

        if (theme.bgMode === "default") {
            return `linear-gradient(
                135deg,
                ${defaults.bg1},
                ${defaults.bg2}
            )`;
        }

        return `linear-gradient(
            ${theme.angle}deg,
            ${theme.bg1},
            ${theme.bg2}
        )`;
    }

    function sidebarStyle(theme) {
        if (theme.sideImg) {
            return `url("${theme.sideImg}")`;
        }

        if (theme.sideAttach &&
            theme.bgMode === "image" &&
            theme.img) {
            return `url("${theme.img}")`;
        }

        if (theme.sideMode === "solid") {
            return theme.side1;
        }

        if (theme.sideMode === "default") {
            return `linear-gradient(
                180deg,
                ${defaults.side1},
                ${defaults.side2}
            )`;
        }

        return `linear-gradient(
            180deg,
            ${theme.side1},
            ${theme.side2}
        )`;
    }

    function writeVariables(element, theme) {
        if (!element) return;

        for (const [key] of colorControls) {
            element.style.setProperty(
                `--${key}`,
                theme[key]
            );
        }

        for (const control of rangeControls) {
            let unit = "";

            if (control.key === "angle") {
                unit = "deg";
            }

            if (
                control.key === "radius" ||
                control.key === "bgBlur"
            ) {
                unit = "px";
            }

            if (control.key === "msgWidth") {
                unit = "%";
            }

            element.style.setProperty(
                `--${control.key}`,
                `${theme[control.key]}${unit}`
            );
        }

        element.style.setProperty(
            "--accent",
            theme.a1
        );

        element.style.setProperty(
            "--accent-2",
            theme.a2
        );

        element.style.setProperty(
            "--text",
            theme.tx
        );

        element.style.setProperty(
            "--zero-outgoing",
            `linear-gradient(
                ${theme.angle}deg,
                ${Z.rgba(theme.a1, theme.bubOp)},
                ${Z.rgba(theme.a2, theme.bubOp)}
            )`
        );

        element.style.setProperty(
            "--zero-incoming",
            Z.rgba(theme.other, theme.bubOp)
        );

        element.style.setProperty(
            "--zero-panel",
            Z.rgba(
                theme.panel,
                theme.surfaceOpacity
            )
        );

        element.style.setProperty(
            "--zero-surface",
            Z.rgba(
                theme.surface,
                theme.surfaceOpacity
            )
        );

        element.style.setProperty(
            "--zero-bar",
            theme.barOn
                ? Z.rgba(theme.bar, theme.surfaceOpacity)
                : "transparent"
        );
    }

    function installThemeCSS() {
        if ($("zeroThemeRuntime")) return;

        const style = create("style");

        style.id = "zeroThemeRuntime";

        style.textContent = `
            body.zero-themed #chatArea {
                color: var(--tx);
                background-color: var(--bg1);
            }

            body.zero-themed #chatWallpaper {
                background-size: cover;
                background-position: center;
                background-repeat: no-repeat;
            }

            body.zero-themed #chatWallpaperOverlay {
                pointer-events: none;
            }

            body.zero-themed #sidebar {
                background-size: cover;
                background-position: center;
            }

            body.zero-themed .message .message-bubble {
                background: var(--zero-incoming);
                color: var(--tx);
                border-radius: var(--radius);
            }

            body.zero-themed .message.outgoing
            .message-bubble {
                background: var(--zero-outgoing);
                color: var(--mtx);
            }

            body.zero-themed .message-text {
                font-size: calc(15px * var(--fontScale));
                white-space: pre-wrap;
                overflow-wrap: anywhere;
            }

            body.zero-themed .message-bubble {
                max-width: min(var(--msgWidth), 760px);
            }

            body.zero-themed .message-reply {
                border-color: var(--reply);
            }

            body.zero-themed .reply-author {
                color: var(--reply);
            }

            body.zero-themed .voice-message {
                color: var(--voiceIn);
            }

            body.zero-themed .outgoing .voice-message {
                color: var(--voiceOut);
            }

            body.zero-themed .chat-header {
                background: var(--zero-bar);
            }

            body.zero-themed .popup-menu {
                background-color: var(--menu);
            }

            body.zero-themed #messageInput {
                color: var(--tx);
            }

            body.zero-themed .reaction-chip.mine {
                border-color: var(--a1);
            }

            body.zero-themed .theme-demo {
                display: flex;
                flex-direction: column;
                gap: 12px;
                padding: 18px;
                min-height: 250px;
                overflow: hidden;
                border-radius: 20px;
                background-position: center;
                background-size: cover;
                isolation: isolate;
                position: relative;
            }

            body.zero-themed .theme-demo-header {
                border-radius: 14px;
                padding: 13px 15px;
                font-size: 14px;
                font-weight: 600;
            }

            body.zero-themed .theme-demo-message {
                padding: 10px 14px;
                max-width: 85%;
                line-height: 1.45;
                width: fit-content;
                overflow-wrap: anywhere;
            }

            body.zero-themed .theme-demo-message.outgoing {
                align-self: flex-end;
            }

            .theme-saved-row {
                display: flex;
                align-items: center;
                gap: 8px;
            }

            .theme-saved-row .theme-preset {
                flex: 1;
            }

            .theme-delete-saved {
                flex-shrink: 0;
                color: #ff91a4;
            }

            .theme-range-detail {
                display: flex;
                justify-content: space-between;
                align-items: center;
                gap: 10px;
            }

            .theme-range-detail output {
                opacity: .75;
                font-variant-numeric: tabular-nums;
            }

            .theme-image-remove {
                margin: 8px 0;
                font-size: 13px;
            }
        `;

        document.head.appendChild(style);
    }

    function applyTheme(theme) {
        const root = document.documentElement;

        const normalized = normalizeTheme(theme);

        document.body.classList.add("zero-themed");

        writeVariables(root, normalized);

        const wallpaper = $("chatWallpaper");

        if (wallpaper) {
            wallpaper.style.background =
                backgroundStyle(normalized);

            wallpaper.style.backgroundSize = "cover";

            wallpaper.style.backgroundPosition =
                "center";

            wallpaper.style.filter =
                `blur(${normalized.bgBlur}px)`;

            wallpaper.style.transform =
                normalized.bgBlur > 0
                    ? "scale(1.12)"
                    : "";
        }

        const overlay = $("chatWallpaperOverlay");

        if (overlay) {
            overlay.style.background =
                `rgba(8, 6, 16, ${normalized.dim})`;
        }

        const sidebar = $("sidebar");

        if (sidebar) {
            const global = normalizeTheme(
                studio.data.g || defaults
            );

            const sidebarTheme =
                studio.activePeerId &&
                !normalized.sideAttach
                    ? global
                    : normalized;

            sidebar.style.background =
                sidebarStyle(sidebarTheme);

            sidebar.style.backgroundPosition =
                "center";

            sidebar.style.backgroundSize =
                "cover";
        }

        Z.setThemeAnimations(
            normalized.animations
        );

        Z.emit("theme:applied", {
            theme: normalized,
            peerId: studio.activePeerId
        });
    }

    function applyForChat(peerId = null) {
        studio.activePeerId = peerId
            ? Number(peerId)
            : null;

        applyTheme(
            currentTheme(studio.activePeerId)
        );
    }

    // =========================================================
    // 05. SERVER STORAGE
    // =========================================================

    async function loadThemes() {
        const generation = studio.generation;

        const result = await get("/api/theme");

        if (generation !== studio.generation) return;

        studio.data = normalizeData(result.theme);

        studio.revision = Number(
            result.revision
        ) || 0;

        applyForChat(studio.activePeerId);
    }

    async function saveData(nextData) {
        if (studio.saving) {
            throw new Error(
                "Дождитесь сохранения оформления."
            );
        }

        const normalized = normalizeData(nextData);

        const size = new Blob([
            JSON.stringify(normalized)
        ]).size;

        if (size > 20000000) {
            throw new Error(
                "Общий размер тем превышает 20 МБ. Удалите часть фоновых изображений."
            );
        }

        const generation = studio.generation;

        studio.saving = true;

        try {
            const result = await put(
                "/api/theme",
                normalized,
                {
                    headers: {
                        "X-Theme-Revision":
                            String(studio.revision)
                    },

                    timeout: 90000
                }
            );

            if (generation !== studio.generation) {
                return false;
            }

            studio.revision = Number(
                result.revision ??
                studio.revision + 1
            );

            studio.data = normalizeData(
                result.theme || normalized
            );

            applyForChat(studio.activePeerId);

            return true;
        } catch (error) {
            if (error.status === 409) {
                await loadThemes();

                toast(
                    "Темы изменены на другом устройстве. Серверные данные обновлены. Проверьте изменения и сохраните ещё раз.",
                    "info",
                    6500
                );

                return false;
            }

            throw error;
        } finally {
            studio.saving = false;
        }
    }

    // =========================================================
    // 06. PREVIEW
    // =========================================================

    function renderPreview() {
        const container = $("themePreview");

        if (!container) return;

        clear(container);

        const theme = normalizeTheme(studio.draft);

        const preview = create("div", "theme-demo");

        writeVariables(preview, theme);

        preview.style.background =
            backgroundStyle(theme);

        preview.style.backgroundSize = "cover";

        preview.style.backgroundPosition = "center";

        preview.style.color = theme.tx;

        preview.style.boxShadow =
            `inset 0 0 0 1000px rgba(0,0,0,${theme.dim})`;

        const header = create(
            "div",
            "theme-demo-header"
        );

        header.style.background = theme.barOn
            ? Z.rgba(theme.bar, theme.surfaceOpacity)
            : "transparent";

        const name = create(
            "div",
            "",
            "ZERO Aurora"
        );

        const status = create(
            "small",
            "",
            "В сети"
        );

        status.style.color = theme.statusOn;

        header.append(name, status);

        const first = create(
            "div",
            "theme-demo-message",
            "Привет! Как тебе новое оформление? ✨"
        );

        first.style.background = Z.rgba(
            theme.other,
            theme.bubOp
        );

        first.style.color = theme.tx;

        const second = create(
            "div",
            "theme-demo-message outgoing",
            "Выглядит отлично! 💜"
        );

        second.style.background =
            `linear-gradient(
                ${theme.angle}deg,
                ${Z.rgba(theme.a1, theme.bubOp)},
                ${Z.rgba(theme.a2, theme.bubOp)}
            )`;

        second.style.color = theme.mtx;

        const third = create(
            "div",
            "theme-demo-message",
            "▶  ▂▅▃▇▆▃▅▂▇▃  0:12"
        );

        third.style.background = Z.rgba(
            theme.other,
            theme.bubOp
        );

        third.style.color = theme.voiceIn;

        for (const element of [first, second, third]) {
            element.style.borderRadius =
                `${theme.radius}px`;

            element.style.maxWidth =
                `${theme.msgWidth}%`;

            element.style.fontSize =
                `${15 * theme.fontScale}px`;
        }

        preview.append(
            header,
            first,
            second,
            third
        );

        container.appendChild(preview);
    }

    // =========================================================
    // 07. COLOR AND RANGE CONTROLS
    // =========================================================

    function displayRangeValue(control, number) {
        if (control.percent) {
            return `${Math.round(number * 100)}%`;
        }

        return `${number}${control.unit || ""}`;
    }

    function buildColorControls() {
        const container = $("themeColorControls");

        if (!container) return;

        clear(container);

        for (const [key, title] of colorControls) {
            const label = create(
                "label",
                "theme-color-control"
            );

            const name = create("span", "", title);

            const input = create("input");

            input.type = "color";
            input.value = studio.draft[key];

            input.dataset.themeColor = key;

            input.addEventListener("input", () => {
                studio.draft[key] = safeColor(
                    input.value,
                    defaults[key]
                );

                renderPreview();
            });

            label.append(name, input);

            container.appendChild(label);
        }
    }

    function buildRangeControls() {
        const container = $("themeRangeControls");

        if (!container) return;

        clear(container);

        for (const control of rangeControls) {
            const label = create(
                "label",
                "theme-range-control"
            );

            const detail = create(
                "div",
                "theme-range-detail"
            );

            const title = create(
                "span",
                "",
                control.name
            );

            const output = create(
                "output",
                "",
                displayRangeValue(
                    control,
                    studio.draft[control.key]
                )
            );

            detail.append(title, output);

            const input = create("input");

            input.type = "range";

            input.min = String(control.min);
            input.max = String(control.max);
            input.step = String(control.step);

            input.value = String(
                studio.draft[control.key]
            );

            input.dataset.themeRange = control.key;

            input.addEventListener("input", () => {
                const number = Number(input.value);

                studio.draft[control.key] = number;

                output.textContent =
                    displayRangeValue(control, number);

                renderPreview();
            });

            label.append(detail, input);

            container.appendChild(label);
        }
    }

    // =========================================================
    // 08. PRESETS
    // =========================================================

    function presetButton(name, theme) {
        const button = create(
            "button",
            "theme-preset"
        );

        button.type = "button";

        const swatches = create(
            "span",
            "theme-swatches"
        );

        for (const key of [
            "bg1",
            "bg2",
            "other",
            "a1",
            "a2"
        ]) {
            const swatch = create("i");

            swatch.style.background =
                safeColor(theme[key]);

            swatches.appendChild(swatch);
        }

        const title = create(
            "span",
            "theme-preset-name",
            name
        );

        button.append(swatches, title);

        button.addEventListener("click", () => {
            studio.draft = normalizeTheme(
                copy(theme)
            );

            renderControls();
        });

        return button;
    }

    function renderPresets() {
        const container = $("themePresets");

        if (!container) return;

        clear(container);

        for (const preset of presets) {
            container.appendChild(
                presetButton(
                    preset.name,
                    preset.theme
                )
            );
        }
    }

    function renderSavedThemes() {
        const container = $("savedThemes");

        if (!container) return;

        clear(container);

        if (!studio.data.s.length) {
            const empty = create(
                "p",
                "empty-description",
                "Ваши сохранённые темы появятся здесь."
            );

            container.appendChild(empty);

            return;
        }

        for (const item of studio.data.s) {
            const row = create(
                "div",
                "theme-saved-row"
            );

            const select = presetButton(
                item.n,
                item.t
            );

            const remove = create(
                "button",
                "icon-button theme-delete-saved",
                "×"
            );

            remove.type = "button";

            remove.title = "Удалить тему";

            remove.addEventListener("click", async () => {
                const accepted = await Z.confirm(
                    "Удалить тему?",
                    `Удалить сохранённую тему «${item.n}»?`,
                    "Удалить",
                    true
                );

                if (!accepted) return;

                const next = copy(studio.data);

                next.s = next.s.filter(
                    (theme) => theme.id !== item.id
                );

                try {
                    if (await saveData(next)) {
                        renderSavedThemes();

                        toast(
                            "Тема удалена.",
                            "success"
                        );
                    }
                } catch (error) {
                    reportError(error);
                }
            });

            row.append(select, remove);

            container.appendChild(row);
        }
    }

    async function savePreset() {
        if (studio.data.s.length >= 30) {
            toast(
                "Можно сохранить не более 30 тем.",
                "error"
            );

            return;
        }

        const name = await Z.prompt(
            "Сохранить тему",
            "Введите название оформления",
            "Моя тема",
            40
        );

        if (!name?.trim()) return;

        const next = copy(studio.data);

        next.s.push({
            id: Z.clientId().slice(0, 40),

            n: name.trim().slice(0, 40),

            t: normalizeTheme(studio.draft)
        });

        if (await saveData(next)) {
            renderSavedThemes();

            toast(
                "Тема сохранена в коллекцию.",
                "success"
            );
        }
    }

    // =========================================================
    // 09. BACKGROUND IMAGES
    // =========================================================

    async function setBackgroundImage(file, sidebar) {
        if (!file) return;

        const generation = ++studio.imageGeneration;

        Z.globalLoading(true);

        try {
            const data = await Z.compressImage(
                file,
                {
                    maxLength: 700000,
                    maxWidth: 1920,
                    maxHeight: 1920,
                    quality: 0.9
                }
            );

            if (
                generation !== studio.imageGeneration ||
                !$("themeStudio")?.open
            ) return;

            if (sidebar) {
                studio.draft.sideImg = data;

                studio.draft.sideAttach = false;
            } else {
                studio.draft.img = data;

                studio.draft.bgMode = "image";
            }

            renderControls();

            toast(
                "Изображение добавлено в предпросмотр.",
                "success"
            );
        } finally {
            Z.globalLoading(false);
        }
    }

    function addImageRemovalButton(
        sourceId,
        buttonId,
        sidebar
    ) {
        const source = $(sourceId);

        if (!source || $(buttonId)) return;

        const button = create(
            "button",
            "secondary-button theme-image-remove",
            "Убрать изображение"
        );

        button.type = "button";

        button.id = buttonId;

        button.addEventListener("click", () => {
            if (sidebar) {
                studio.draft.sideImg = "";
            } else {
                studio.draft.img = "";

                if (studio.draft.bgMode === "image") {
                    studio.draft.bgMode = "gradient";
                }
            }

            renderControls();
        });

        source.after(button);
    }

    // =========================================================
    // 10. STUDIO WINDOW
    // =========================================================

    function renderControls() {
        setValue("themeScope", studio.scope);

        setValue(
            "themeBackgroundMode",
            studio.draft.bgMode
        );

        setValue(
            "themeSideMode",
            studio.draft.sideMode
        );

        setChecked(
            "themeSideAttach",
            studio.draft.sideAttach
        );

        setChecked(
            "themeBarOn",
            studio.draft.barOn
        );

        setChecked(
            "themeAnimations",
            studio.draft.animations
        );

        visible(
            "themeRemoveImage",
            Boolean(studio.draft.img)
        );

        visible(
            "themeRemoveSideImage",
            Boolean(studio.draft.sideImg)
        );

        buildColorControls();

        buildRangeControls();

        renderPresets();

        renderSavedThemes();

        renderPreview();
    }

    async function open(scope = "global", peerId = null) {
        const currentPeer =
            peerId || Z.chat?.state?.peerId;

        studio.peerId = currentPeer
            ? Number(currentPeer)
            : null;

        studio.scope =
            scope === "chat" && studio.peerId
                ? "chat"
                : "global";

        const chatOption = $("themeScope")
            ?.querySelector('option[value="chat"]');

        if (chatOption) {
            chatOption.disabled = !studio.peerId;
        }

        studio.draft = copy(
            currentTheme(
                studio.scope === "chat"
                    ? studio.peerId
                    : null
            )
        );

        renderControls();

        openDialog("themeStudio");
    }

    async function applyChanges() {
        const next = copy(studio.data);

        const theme = normalizeTheme(studio.draft);

        if (
            theme.bgMode === "image" &&
            !theme.img
        ) {
            toast(
                "Сначала выберите фоновое изображение.",
                "error"
            );

            return;
        }

        if (studio.scope === "chat") {
            if (!studio.peerId) {
                toast(
                    "Сначала откройте переписку.",
                    "error"
                );

                return;
            }

            if (
                !next.c[String(studio.peerId)] &&
                Object.keys(next.c).length >= 500
            ) {
                toast(
                    "Достигнут предел индивидуальных тем.",
                    "error"
                );

                return;
            }

            next.c[String(studio.peerId)] = theme;
        } else {
            next.g = theme;
        }

        const button = $("themeApply");

        Z.setBusy(button, true);

        try {
            if (await saveData(next)) {
                closeDialog("themeStudio");

                toast(
                    studio.scope === "chat"
                        ? "Оформление чата сохранено."
                        : "Общая тема сохранена.",
                    "success"
                );
            }
        } finally {
            Z.setBusy(button, false);
        }
    }

    async function resetTheme() {
        const chatScope =
            studio.scope === "chat" &&
            studio.peerId;

        const accepted = await Z.confirm(
            "Сбросить оформление?",
            chatScope
                ? "Для этого чата будет использована общая тема."
                : "Вернуть стандартное оформление Aurora?",
            "Сбросить"
        );

        if (!accepted) return;

        const next = copy(studio.data);

        if (chatScope) {
            delete next.c[String(studio.peerId)];
        } else {
            next.g = null;
        }

        if (await saveData(next)) {
            studio.draft = copy(
                currentTheme(
                    chatScope ? studio.peerId : null
                )
            );

            renderControls();

            toast(
                "Оформление сброшено.",
                "success"
            );
        }
    }

    // =========================================================
    // 11. EVENT HANDLERS
    // =========================================================

    function init() {
        if (studio.initialized) return;

        studio.initialized = true;

        installThemeCSS();

        addImageRemovalButton(
            "themeChooseImage",
            "themeRemoveImage",
            false
        );

        addImageRemovalButton(
            "themeChooseSideImage",
            "themeRemoveSideImage",
            true
        );

        listen("themeScope", "change", () => {
            const scope = value("themeScope");

            studio.scope =
                scope === "chat" && studio.peerId
                    ? "chat"
                    : "global";

            studio.draft = copy(
                currentTheme(
                    studio.scope === "chat"
                        ? studio.peerId
                        : null
                )
            );

            renderControls();
        });

        listen("themeBackgroundMode", "change", () => {
            studio.draft.bgMode =
                value("themeBackgroundMode");

            renderPreview();
        });

        listen("themeSideMode", "change", () => {
            studio.draft.sideMode =
                value("themeSideMode");

            renderPreview();
        });

        listen("themeSideAttach", "change", () => {
            studio.draft.sideAttach =
                checked("themeSideAttach");

            renderPreview();
        });

        listen("themeBarOn", "change", () => {
            studio.draft.barOn =
                checked("themeBarOn");

            renderPreview();
        });

        listen("themeAnimations", "change", () => {
            studio.draft.animations =
                checked("themeAnimations");

            renderPreview();
        });

        listen("themeChooseImage", "click", (event) => {
            event.preventDefault();

            $("themeImageFile")?.click();
        });

        listen("themeChooseSideImage", "click", (event) => {
            event.preventDefault();

            $("themeSideImageFile")?.click();
        });

        listen("themeImageFile", "change", (event) => {
            const file = event.target.files?.[0];

            event.target.value = "";

            setBackgroundImage(
                file,
                false
            ).catch(reportError);
        });

        listen("themeSideImageFile", "change", (event) => {
            const file = event.target.files?.[0];

            event.target.value = "";

            setBackgroundImage(
                file,
                true
            ).catch(reportError);
        });

        listen("themeSavePreset", "click", (event) => {
            event.preventDefault();

            savePreset().catch(reportError);
        });

        listen("themeReset", "click", (event) => {
            event.preventDefault();

            resetTheme().catch(reportError);
        });

        listen("themeApply", "click", (event) => {
            event.preventDefault();

            applyChanges().catch(reportError);
        });

        listen("themeStudio", "close", () => {
            studio.imageGeneration += 1;

            studio.draft = { ...defaults };

            clear("themePreview");
        });
    }

    // =========================================================
    // 12. LIFECYCLE
    // =========================================================

    async function start() {
        if (studio.started) return;

        studio.started = true;

        studio.generation += 1;

        studio.activePeerId = null;

        applyTheme(defaults);

        try {
            await loadThemes();
        } catch (error) {
            if (
                error.name !== "AbortError" &&
                error.status !== 401
            ) {
                reportError(error);
            }
        }
    }

    function stop() {
        studio.started = false;

        studio.generation += 1;
        studio.imageGeneration += 1;

        studio.data = {
            g: null,
            c: {},
            s: []
        };

        studio.draft = { ...defaults };

        studio.revision = 0;

        studio.activePeerId = null;
        studio.peerId = null;

        studio.saving = false;

        applyTheme(defaults);

        document.body.classList.remove("zero-themed");

        const wallpaper = $("chatWallpaper");

        if (wallpaper) {
            wallpaper.style.background = "";
            wallpaper.style.filter = "";
            wallpaper.style.transform = "";
        }

        if ($("sidebar")) {
            $("sidebar").style.background = "";
        }

        if ($("chatWallpaperOverlay")) {
            $("chatWallpaperOverlay").style.background = "";
        }

        clear("themePreview");
        clear("savedThemes");
    }

    Object.assign(Themes, {
        init,
        start,
        stop,

        open,
        applyForChat,

        load: loadThemes,

        current: currentTheme,

        defaults,
        presets,

        normalizeTheme,
        normalizeData
    });

})();
