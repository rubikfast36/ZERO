/*
 * ZERO Messenger
 * Version 0.20 — Aurora
 *
 * Application core
 * Authentication
 * API client
 * Navigation
 * Shared utilities
 * Session management
 */

(() => {
    "use strict";

    // =========================================================
    // 01. GLOBAL APPLICATION
    // =========================================================

    const ZERO = window.ZERO = window.ZERO || {};

    const VERSION = "0.20";
    const CODENAME = "Aurora";

    const TOKEN_KEY = "zero_aurora_token";

    const $ = (id) => document.getElementById(id);

    const $$ = (selector, root = document) =>
        Array.from(root.querySelectorAll(selector));

    const state = {
        version: VERSION,
        codename: CODENAME,

        token: null,

        me: null,
        profile: null,
        email: null,
        privacy: null,

        authenticated: false,
        initialized: false,

        connected: navigator.onLine,
        sessionGeneration: 0,

        activePeer: null,
        activeProfile: null,

        chats: [],
        saved: null,

        currentSection: "chats",
        currentFilter: "all",

        signup: null,
        resetToken: null,

        presenceTimer: null,
        notificationTimer: null,
        notificationCursor: null,

        animations: {},
        preferences: {},

        loading: 0
    };

    ZERO.state = state;
    ZERO.version = VERSION;
    ZERO.codename = CODENAME;

    ZERO.$ = $;
    ZERO.$$ = $$;

    // =========================================================
    // 02. SAFE STORAGE
    // =========================================================

    const storage = {
        get(key, fallback = null) {
            try {
                const value = localStorage.getItem(key);

                return value === null
                    ? fallback
                    : value;
            } catch {
                return fallback;
            }
        },

        set(key, value) {
            try {
                localStorage.setItem(key, String(value));
                return true;
            } catch {
                return false;
            }
        },

        remove(key) {
            try {
                localStorage.removeItem(key);
            } catch {
                // Storage may be unavailable.
            }
        },

        json(key, fallback = {}) {
            try {
                const raw = localStorage.getItem(key);

                if (!raw) {
                    return fallback;
                }

                return JSON.parse(raw);
            } catch {
                return fallback;
            }
        },

        saveJSON(key, value) {
            try {
                localStorage.setItem(
                    key,
                    JSON.stringify(value)
                );

                return true;
            } catch {
                return false;
            }
        }
    };

    ZERO.storage = storage;

    state.token = storage.get(TOKEN_KEY);

    // =========================================================
    // 03. EVENT SYSTEM
    // =========================================================

    const eventBus = new EventTarget();

    function emit(name, detail = {}) {
        eventBus.dispatchEvent(
            new CustomEvent(name, { detail })
        );
    }

    function on(name, handler) {
        const listener = (event) => {
            handler(event.detail);
        };

        eventBus.addEventListener(name, listener);

        return () => {
            eventBus.removeEventListener(name, listener);
        };
    }

    ZERO.emit = emit;
    ZERO.on = on;

    // =========================================================
    // 04. DOM HELPERS
    // =========================================================

    function show(element) {
        if (typeof element === "string") {
            element = $(element);
        }

        if (element) {
            element.hidden = false;
        }
    }

    function hide(element) {
        if (typeof element === "string") {
            element = $(element);
        }

        if (element) {
            element.hidden = true;
        }
    }

    function visible(element, condition) {
        if (condition) {
            show(element);
        } else {
            hide(element);
        }
    }

    function text(element, value) {
        if (typeof element === "string") {
            element = $(element);
        }

        if (element) {
            element.textContent = String(value ?? "");
        }
    }

    function value(id) {
        return $(id)?.value ?? "";
    }

    function setValue(id, newValue) {
        const element = $(id);

        if (element) {
            element.value = newValue ?? "";
        }
    }

    function checked(id) {
        return Boolean($(id)?.checked);
    }

    function setChecked(id, status) {
        const element = $(id);

        if (element) {
            element.checked = Boolean(status);
        }
    }

    function clear(element) {
        if (typeof element === "string") {
            element = $(element);
        }

        if (element) {
            element.replaceChildren();
        }
    }

    function create(tag, className = "", content = null) {
        const element = document.createElement(tag);

        if (className) {
            element.className = className;
        }

        if (content !== null) {
            element.textContent = String(content);
        }

        return element;
    }

    function listen(id, event, handler, options = {}) {
        const element = typeof id === "string"
            ? $(id)
            : id;

        if (element) {
            element.addEventListener(
                event,
                handler,
                options
            );
        }
    }

    function focusInput(id) {
        const element = $(id);

        if (!element) {
            return;
        }

        requestAnimationFrame(() => {
            if (!element.hidden && element.isConnected) {
                element.focus({
                    preventScroll: true
                });
            }
        });
    }

    function cloneTemplate(id) {
        const template = $(id);

        if (!template?.content) {
            throw new Error(
                `Шаблон ${id} не найден`
            );
        }

        return template.content
            .firstElementChild
            .cloneNode(true);
    }

    function setBusy(button, busy) {
        if (!button) {
            return;
        }

        if (busy) {
            if (button.dataset.busy === "1") {
                return;
            }

            button.dataset.busy = "1";

            button.dataset.previousDisabled =
                button.disabled ? "1" : "0";

            button.disabled = true;

            button.classList.add("is-loading");

            button.setAttribute(
                "aria-busy",
                "true"
            );
        } else {
            if (button.dataset.busy !== "1") {
                return;
            }

            button.disabled =
                button.dataset.previousDisabled === "1";

            delete button.dataset.busy;
            delete button.dataset.previousDisabled;

            button.classList.remove("is-loading");

            button.removeAttribute("aria-busy");
        }
    }

    function submitButton(form) {
        return form?.querySelector(
            'button[type="submit"], input[type="submit"]'
        );
    }

    function globalLoading(enabled) {
        if (enabled) {
            state.loading += 1;
        } else {
            state.loading = Math.max(
                0,
                state.loading - 1
            );
        }

        visible(
            "globalLoader",
            state.loading > 0
        );
    }

    Object.assign(ZERO, {
        show,
        hide,
        visible,
        text,
        value,
        setValue,
        checked,
        setChecked,
        clear,
        create,
        listen,
        focusInput,
        cloneTemplate,
        setBusy,
        submitButton,
        globalLoading
    });

    // =========================================================
    // 05. COMMON UTILITIES
    // =========================================================

    function sleep(ms) {
        return new Promise((resolve) => {
            setTimeout(resolve, ms);
        });
    }

    function debounce(fn, delay = 250) {
        let timer = null;

        function wrapped(...args) {
            clearTimeout(timer);

            timer = setTimeout(() => {
                fn.apply(this, args);
            }, delay);
        }

        wrapped.cancel = () => {
            clearTimeout(timer);
        };

        return wrapped;
    }

    function clamp(number, min, max) {
        return Math.min(
            max,
            Math.max(min, number)
        );
    }

    function bool(input, fallback = false) {
        if (input === undefined || input === null) {
            return fallback;
        }

        if (typeof input === "string") {
            return ![
                "0",
                "false",
                "no",
                "off",
                ""
            ].includes(input.toLowerCase());
        }

        return Boolean(input);
    }

    function safeJSON(input, fallback = {}) {
        if (!input) {
            return fallback;
        }

        if (typeof input === "object") {
            return input;
        }

        try {
            return JSON.parse(input);
        } catch {
            return fallback;
        }
    }

    function safeColor(input, fallback = "#8064bd") {
        const color = String(input ?? "").trim();

        return /^#[0-9a-fA-F]{6}$/.test(color)
            ? color
            : fallback;
    }

    function rgba(color, opacity = 1) {
        const hex = safeColor(color)
            .replace("#", "");

        const red = parseInt(hex.slice(0, 2), 16);
        const green = parseInt(hex.slice(2, 4), 16);
        const blue = parseInt(hex.slice(4, 6), 16);

        return `rgba(${red}, ${green}, ${blue}, ${
            clamp(Number(opacity) || 0, 0, 1)
        })`;
    }

    function clientId() {
        if (window.crypto?.randomUUID) {
            return window.crypto.randomUUID();
        }

        const bytes = new Uint8Array(16);

        window.crypto.getRandomValues(bytes);

        return Array.from(bytes)
            .map((byte) =>
                byte.toString(16).padStart(2, "0")
            )
            .join("");
    }

    function truncate(input, length = 100) {
        const source = String(input ?? "");

        const characters = Array.from(source);

        if (characters.length <= length) {
            return source;
        }

        return characters
            .slice(0, length)
            .join("") + "…";
    }

    function formatBytes(bytes) {
        const size = Number(bytes) || 0;

        if (size < 1024) {
            return `${size} Б`;
        }

        if (size < 1024 * 1024) {
            return `${(size / 1024).toFixed(1)} КБ`;
        }

        if (size < 1024 * 1024 * 1024) {
            return `${
                (size / 1024 / 1024).toFixed(1)
            } МБ`;
        }

        return `${
            (size / 1024 / 1024 / 1024).toFixed(2)
        } ГБ`;
    }

    function formatDuration(seconds) {
        const full = Math.max(
            0,
            Math.floor(Number(seconds) || 0)
        );

        const hours = Math.floor(full / 3600);

        const minutes = Math.floor(
            (full % 3600) / 60
        );

        const remaining = full % 60;

        const mm = String(minutes).padStart(2, "0");

        const ss = String(remaining).padStart(2, "0");

        if (hours > 0) {
            return `${hours}:${mm}:${ss}`;
        }

        return `${mm}:${ss}`;
    }

    function isMobile() {
        return window.matchMedia(
            "(max-width: 640px)"
        ).matches;
    }

    function parseDate(input) {
        if (!input) {
            return null;
        }

        if (input instanceof Date) {
            return input;
        }

        let source = String(input).trim();

        if (
            /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}/
                .test(source)
        ) {
            source = source.replace(" ", "T");
        }

        if (
            /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?$/
                .test(source)
        ) {
            source += "Z";
        }

        const result = new Date(source);

        return Number.isNaN(result.getTime())
            ? null
            : result;
    }

    function formatTime(input) {
        const date = parseDate(input);

        if (!date) {
            return "";
        }

        return date.toLocaleTimeString("ru-RU", {
            hour: "2-digit",
            minute: "2-digit"
        });
    }

    function formatDate(input, withTime = false) {
        const date = parseDate(input);

        if (!date) {
            return "";
        }

        const options = {
            day: "numeric",
            month: "long",
            year: "numeric"
        };

        if (withTime) {
            options.hour = "2-digit";
            options.minute = "2-digit";
        }

        return date.toLocaleString(
            "ru-RU",
            options
        );
    }

    function dayKey(input) {
        const date = parseDate(input);

        if (!date) {
            return "";
        }

        return [
            date.getFullYear(),
            date.getMonth() + 1,
            date.getDate()
        ].join("-");
    }

    function dayLabel(input) {
        const date = parseDate(input);

        if (!date) {
            return "";
        }

        const today = new Date();

        const yesterday = new Date();

        yesterday.setDate(
            yesterday.getDate() - 1
        );

        if (dayKey(date) === dayKey(today)) {
            return "Сегодня";
        }

        if (dayKey(date) === dayKey(yesterday)) {
            return "Вчера";
        }

        return date.toLocaleDateString("ru-RU", {
            day: "numeric",
            month: "long",
            ...(date.getFullYear() !== today.getFullYear()
                ? { year: "numeric" }
                : {})
        });
    }

    function chatTime(input) {
        const date = parseDate(input);

        if (!date) {
            return "";
        }

        const today = new Date();

        if (dayKey(date) === dayKey(today)) {
            return formatTime(date);
        }

        const yesterday = new Date();

        yesterday.setDate(
            yesterday.getDate() - 1
        );

        if (dayKey(date) === dayKey(yesterday)) {
            return "Вчера";
        }

        return date.toLocaleDateString("ru-RU", {
            day: "2-digit",
            month: "2-digit",
            ...(date.getFullYear() !== today.getFullYear()
                ? { year: "2-digit" }
                : {})
        });
    }

    Object.assign(ZERO, {
        sleep,
        debounce,
        clamp,
        bool,
        safeJSON,
        safeColor,
        rgba,
        clientId,
        truncate,
        formatBytes,
        formatDuration,
        isMobile,
        parseDate,
        formatTime,
        formatDate,
        dayKey,
        dayLabel,
        chatTime
    });

    // =========================================================
    // 06. TOAST NOTIFICATIONS
    // =========================================================

    function toast(
        message,
        type = "info",
        duration = 3500
    ) {
        const container = $("toastContainer");

        if (!container) {
            console.warn(message);
            return;
        }

        const allowedTypes = [
            "info",
            "success",
            "error"
        ];

        if (!allowedTypes.includes(type)) {
            type = "info";
        }

        const item = create(
            "div",
            `toast toast-${type}`
        );

        item.setAttribute(
            "role",
            type === "error" ? "alert" : "status"
        );

        const messageElement = create(
            "div",
            "toast-text",
            message
        );

        const closeButton = create(
            "button",
            "toast-close",
            "×"
        );

        closeButton.type = "button";

        closeButton.setAttribute(
            "aria-label",
            "Закрыть"
        );

        item.append(
            messageElement,
            closeButton
        );

        let timer = null;
        let removed = false;

        function remove() {
            if (removed) {
                return;
            }

            removed = true;

            clearTimeout(timer);

            if (
                typeof item.animate === "function" &&
                !document.body.classList.contains(
                    "animations-disabled"
                )
            ) {
                const animation = item.animate(
                    [
                        {
                            opacity: 1,
                            transform: "translateY(0)"
                        },
                        {
                            opacity: 0,
                            transform: "translateY(10px)"
                        }
                    ],
                    {
                        duration: 180,
                        easing: "ease-in",
                        fill: "forwards"
                    }
                );

                animation.finished
                    .catch(() => {})
                    .finally(() => item.remove());
            } else {
                item.remove();
            }
        }

        closeButton.addEventListener(
            "click",
            remove
        );

        container.appendChild(item);

        while (container.children.length > 5) {
            container.firstElementChild.remove();
        }

        if (duration > 0) {
            timer = setTimeout(
                remove,
                duration
            );
        }

        return remove;
    }

    ZERO.toast = toast;

    // =========================================================
    // 07. API ERRORS
    // =========================================================

    class APIError extends Error {
        constructor(
            message,
            status = 0,
            data = {}
        ) {
            super(message);

            this.name = "APIError";
            this.status = status;
            this.data = data;
        }
    }

    function getErrorMessage(error) {
        if (error instanceof APIError) {
            return error.message;
        }

        if (error?.name === "AbortError") {
            return "Запрос отменён.";
        }

        if (!navigator.onLine) {
            return "Нет подключения к интернету.";
        }

        return error?.message ||
            "Произошла неизвестная ошибка.";
    }

    function reportError(error) {
        if (error?.name === "AbortError") {
            return;
        }

        if (error?.status === 401 &&
            !state.authenticated) {
            return;
        }

        toast(
            getErrorMessage(error),
            "error",
            4500
        );
    }

    ZERO.APIError = APIError;
    ZERO.getErrorMessage = getErrorMessage;
    ZERO.reportError = reportError;

    // =========================================================
    // 08. CONNECTION STATUS
    // =========================================================

    function setConnection(connected) {
        const previous = state.connected;

        state.connected = Boolean(connected);

        const indicator = $("connectionStatus");

        if (indicator) {
            indicator.classList.toggle(
                "connected",
                state.connected
            );

            indicator.classList.toggle(
                "disconnected",
                !state.connected
            );

            indicator.title = state.connected
                ? "Подключено"
                : "Нет соединения";

            indicator.setAttribute(
                "aria-label",
                indicator.title
            );
        }

        visible(
            "offlineBanner",
            !state.connected
        );

        if (previous !== state.connected) {
            emit("connection", {
                connected: state.connected
            });
        }
    }

    ZERO.setConnection = setConnection;

    // =========================================================
    // 09. API CLIENT
    // =========================================================

    const activeRequests = new Set();

    async function api(path, options = {}) {
        if (
            typeof path !== "string" ||
            !path.startsWith("/api/")
        ) {
            throw new APIError(
                "Недопустимый адрес запроса."
            );
        }

        const {
            method = "GET",
            body,
            headers = {},
            auth = true,
            signal = null,
            timeout = 25000,
            responseType = "json"
        } = options;

        const generation = state.sessionGeneration;

        const requestToken = state.token;

        if (auth && !requestToken) {
            throw new APIError(
                "Необходимо войти в аккаунт.",
                401
            );
        }

        const controller = new AbortController();

        activeRequests.add(controller);

        let timedOut = false;

        const requestHeaders = new Headers(headers);

        requestHeaders.set(
            "Accept",
            responseType === "blob"
                ? "*/*"
                : "application/json"
        );

        if (auth) {
            requestHeaders.set(
                "Authorization",
                `Bearer ${requestToken}`
            );
        }

        let requestBody;

        if (body !== undefined && body !== null) {
            if (
                body instanceof FormData ||
                body instanceof Blob
            ) {
                requestBody = body;
            } else {
                requestHeaders.set(
                    "Content-Type",
                    "application/json"
                );

                requestBody = JSON.stringify(body);
            }
        }

        const abortExternal = () => {
            controller.abort();
        };

        if (signal) {
            if (signal.aborted) {
                controller.abort();
            } else {
                signal.addEventListener(
                    "abort",
                    abortExternal,
                    { once: true }
                );
            }
        }

        const timeoutId = timeout > 0
            ? setTimeout(() => {
                timedOut = true;
                controller.abort();
            }, timeout)
            : null;

        try {
            const response = await fetch(path, {
                method: method.toUpperCase(),
                headers: requestHeaders,
                body: requestBody,
                signal: controller.signal,
                cache: "no-store",
                credentials: "same-origin",
                redirect: "error"
            });

            setConnection(true);

            if (
                auth &&
                generation !== state.sessionGeneration
            ) {
                throw new DOMException(
                    "Сессия изменилась",
                    "AbortError"
                );
            }

            if (
                responseType === "blob" &&
                response.ok
            ) {
                return await response.blob();
            }

            let data = {};

            if (response.status !== 204) {
                const raw = await response.text();

                if (raw) {
                    try {
                        data = JSON.parse(raw);
                    } catch {
                        if (response.ok) {
                            throw new APIError(
                                "Сервер вернул некорректный ответ.",
                                response.status
                            );
                        }
                    }
                }
            }

            if (!response.ok) {
                let message = data?.error;

                if (!message) {
                    switch (response.status) {
                        case 400:
                            message = "Неверные данные.";
                            break;

                        case 401:
                            message = "Сессия недействительна.";
                            break;

                        case 403:
                            message = "Доступ запрещён.";
                            break;

                        case 404:
                            message = "Данные не найдены.";
                            break;

                        case 409:
                            message = "Данные были изменены.";
                            break;

                        case 413:
                            message = "Слишком большой файл.";
                            break;

                        case 429:
                            message = "Слишком много запросов.";
                            break;

                        case 503:
                            message = "Сервис временно недоступен.";
                            break;

                        default:
                            message = "Ошибка сервера.";
                    }
                }

                if (
                    response.status === 401 &&
                    auth &&
                    requestToken === state.token
                ) {
                    expireSession();
                }

                throw new APIError(
                    message,
                    response.status,
                    data
                );
            }

            if (
                auth &&
                generation !== state.sessionGeneration
            ) {
                throw new DOMException(
                    "Сессия изменилась",
                    "AbortError"
                );
            }

            return data;
        } catch (error) {
            if (timedOut) {
                throw new APIError(
                    "Сервер слишком долго не отвечает.",
                    0
                );
            }

            if (error?.name === "AbortError") {
                throw error;
            }

            if (error instanceof APIError) {
                throw error;
            }

            setConnection(false);

            throw new APIError(
                navigator.onLine
                    ? "Не удалось подключиться к серверу."
                    : "Нет подключения к интернету.",
                0
            );
        } finally {
            clearTimeout(timeoutId);

            activeRequests.delete(controller);

            if (signal) {
                signal.removeEventListener(
                    "abort",
                    abortExternal
                );
            }
        }
    }

    function get(path, options = {}) {
        return api(path, {
            ...options,
            method: "GET"
        });
    }

    function post(path, body = {}, options = {}) {
        return api(path, {
            ...options,
            method: "POST",
            body
        });
    }

    function put(path, body = {}, options = {}) {
        return api(path, {
            ...options,
            method: "PUT",
            body
        });
    }

    function patch(path, body = {}, options = {}) {
        return api(path, {
            ...options,
            method: "PATCH",
            body
        });
    }

    function del(path, body, options = {}) {
        return api(path, {
            ...options,
            method: "DELETE",
            body
        });
    }

    function abortAllRequests() {
        for (const controller of activeRequests) {
            controller.abort();
        }

        activeRequests.clear();
    }

    function query(path, params = {}) {
        const search = new URLSearchParams();

        for (const [key, item] of Object.entries(params)) {
            if (
                item !== undefined &&
                item !== null &&
                item !== ""
            ) {
                search.set(key, String(item));
            }
        }

        const string = search.toString();

        return string
            ? `${path}?${string}`
            : path;
    }

    Object.assign(ZERO, {
        api,
        get,
        post,
        put,
        patch,
        del,
        query,
        abortAllRequests
    });

    // =========================================================
    // 10. DIALOGS
    // =========================================================

    function dialogElement(input) {
        return typeof input === "string"
            ? $(input)
            : input;
    }

    function openDialog(input) {
        const dialog = dialogElement(input);

        if (!dialog) {
            return;
        }

        closeMenus();

        if (dialog.open) {
            return;
        }

        if (typeof dialog.showModal === "function") {
            dialog.showModal();
        } else {
            dialog.setAttribute("open", "");
        }

        document.body.classList.add("has-modal");

        emit("dialog:open", {
            id: dialog.id
        });
    }

    function closeDialog(input) {
        const dialog = dialogElement(input);

        if (!dialog?.open) {
            return;
        }

        if (typeof dialog.close === "function") {
            dialog.close();
        } else {
            dialog.removeAttribute("open");
        }

        if (!document.querySelector("dialog[open]")) {
            document.body.classList.remove("has-modal");
        }
    }

    function closeAllDialogs() {
        $$("dialog[open]")
            .reverse()
            .forEach(closeDialog);

        document.body.classList.remove("has-modal");
    }

    function initDialogs() {
        document.addEventListener("click", (event) => {
            const button = event.target.closest(
                "[data-close]"
            );

            if (!button) {
                return;
            }

            event.preventDefault();

            const targetId = button.dataset.close;

            const dialog = targetId
                ? $(targetId) || button.closest("dialog")
                : button.closest("dialog");

            closeDialog(dialog);
        });

        $$("dialog").forEach((dialog) => {
            dialog.addEventListener("close", () => {
                if (!document.querySelector("dialog[open]")) {
                    document.body.classList.remove(
                        "has-modal"
                    );
                }

                emit("dialog:close", {
                    id: dialog.id
                });
            });

            dialog.addEventListener("click", (event) => {
                if (event.target !== dialog) {
                    return;
                }

                if ([
                    "circleRecorder"
                ].includes(dialog.id)) {
                    return;
                }

                const bounds =
                    dialog.getBoundingClientRect();

                const outside =
                    event.clientX < bounds.left ||
                    event.clientX > bounds.right ||
                    event.clientY < bounds.top ||
                    event.clientY > bounds.bottom;

                if (outside) {
                    closeDialog(dialog);
                }
            });
        });
    }

    let confirmResolver = null;

    function confirmAction(
        title,
        message,
        acceptText = "Подтвердить",
        danger = false
    ) {
        return new Promise((resolve) => {
            if (confirmResolver) {
                resolve(false);
                return;
            }

            const dialog = $("confirmDialog");

            if (!dialog) {
                resolve(
                    window.confirm(`${title}\n\n${message}`)
                );

                return;
            }

            confirmResolver = resolve;

            text("confirmTitle", title);
            text("confirmText", message);
            text("confirmAccept", acceptText);

            $("confirmAccept")?.classList.toggle(
                "danger",
                danger
            );

            openDialog(dialog);
        });
    }

    function finishConfirm(result) {
        const resolver = confirmResolver;

        confirmResolver = null;

        closeDialog("confirmDialog");

        if (resolver) {
            resolver(result);
        }
    }

    let promptResolver = null;

    function promptAction(
        title,
        label,
        initial = "",
        maxLength = 40
    ) {
        return new Promise((resolve) => {
            if (promptResolver) {
                resolve(null);
                return;
            }

            promptResolver = resolve;

            text("promptTitle", title);
            text("promptLabel", label);

            setValue("promptInput", initial);

            if ($("promptInput")) {
                $("promptInput").maxLength = maxLength;
            }

            openDialog("promptDialog");

            focusInput("promptInput");
        });
    }

    function finishPrompt(result) {
        const resolver = promptResolver;

        promptResolver = null;

        closeDialog("promptDialog");

        if (resolver) {
            resolver(result);
        }
    }

    function initConfirmDialogs() {
        listen("confirmAccept", "click", (event) => {
            event.preventDefault();
            finishConfirm(true);
        });

        listen("confirmCancel", "click", (event) => {
            event.preventDefault();
            finishConfirm(false);
        });

        listen("confirmDialog", "close", () => {
            if (confirmResolver && !$("confirmDialog").open) {
                const resolver = confirmResolver;

                confirmResolver = null;

                resolver(false);
            }
        });

        listen("promptForm", "submit", (event) => {
            event.preventDefault();

            finishPrompt(
                value("promptInput").trim()
            );
        });

        listen("promptCancel", "click", (event) => {
            event.preventDefault();
            finishPrompt(null);
        });

        listen("promptDialog", "close", () => {
            if (promptResolver && !$("promptDialog").open) {
                const resolver = promptResolver;

                promptResolver = null;

                resolver(null);
            }
        });
    }

    Object.assign(ZERO, {
        openDialog,
        closeDialog,
        closeAllDialogs,
        confirm: confirmAction,
        prompt: promptAction
    });

    // =========================================================
    // 11. POPUP MENUS
    // =========================================================

    const popupIds = [
        "mainMenu",
        "chatContextMenu",
        "messageContextMenu",
        "attachmentMenu",
        "emojiPicker",
        "reactionPicker"
    ];

    function closeMenus(except = null) {
        for (const id of popupIds) {
            if (id !== except) {
                hide(id);
            }
        }
    }

    function positionPopup(
        input,
        anchorOrX,
        y = null
    ) {
        const popup = dialogElement(input);

        if (!popup) {
            return;
        }

        closeMenus(popup.id);

        show(popup);

        popup.style.position = "fixed";
        popup.style.visibility = "hidden";

        popup.style.left = "0px";
        popup.style.top = "0px";
        popup.style.right = "auto";
        popup.style.bottom = "auto";

        const margin = 10;

        const viewportWidth =
            window.visualViewport?.width ||
            window.innerWidth;

        const viewportHeight =
            window.visualViewport?.height ||
            window.innerHeight;

        const offsetLeft =
            window.visualViewport?.offsetLeft || 0;

        const offsetTop =
            window.visualViewport?.offsetTop || 0;

        popup.style.maxHeight =
            `${Math.max(120, viewportHeight - 24)}px`;

        popup.style.maxWidth =
            `${Math.max(120, viewportWidth - 20)}px`;

        popup.style.overflowY = "auto";

        const bounds = popup.getBoundingClientRect();

        let targetX = margin;
        let targetY = margin;

        if (
            anchorOrX &&
            typeof anchorOrX.getBoundingClientRect ===
                "function"
        ) {
            const anchor =
                anchorOrX.getBoundingClientRect();

            targetX = anchor.left;

            targetY = anchor.bottom + 8;

            if (
                targetY + bounds.height >
                viewportHeight + offsetTop - margin
            ) {
                targetY =
                    anchor.top - bounds.height - 8;
            }

            if (
                targetX + bounds.width >
                viewportWidth + offsetLeft - margin
            ) {
                targetX =
                    anchor.right - bounds.width;
            }
        } else {
            targetX = Number(anchorOrX) || margin;
            targetY = Number(y) || margin;
        }

        const minX = offsetLeft + margin;
        const minY = offsetTop + margin;

        const maxX = Math.max(
            minX,
            offsetLeft +
                viewportWidth -
                bounds.width -
                margin
        );

        const maxY = Math.max(
            minY,
            offsetTop +
                viewportHeight -
                bounds.height -
                margin
        );

        popup.style.left =
            `${clamp(targetX, minX, maxX)}px`;

        popup.style.top =
            `${clamp(targetY, minY, maxY)}px`;

        popup.style.visibility = "";
    }

    function togglePopup(id, anchor) {
        const popup = $(id);

        if (!popup) {
            return;
        }

        if (!popup.hidden) {
            hide(popup);
            return;
        }

        positionPopup(popup, anchor);
    }

    function initPopupMenus() {
        document.addEventListener(
            "pointerdown",
            (event) => {
                const target = event.target;

                if (
                    target.closest(".popup-menu") ||
                    target.closest("#emojiPicker") ||
                    target.closest("#reactionPicker") ||
                    target.closest('[data-action="main-menu"]') ||
                    target.closest("#chatMenuButton") ||
                    target.closest("#attachmentButton") ||
                    target.closest("#emojiButton")
                ) {
                    return;
                }

                closeMenus();
            }
        );

        document.addEventListener(
            "keydown",
            (event) => {
                if (event.key === "Escape") {
                    closeMenus();
                }
            }
        );

        window.addEventListener(
            "resize",
            debounce(() => {
                closeMenus();
            }, 150)
        );
    }

    Object.assign(ZERO, {
        closeMenus,
        positionPopup,
        togglePopup
    });

    // =========================================================
    // 12. PROFILE DISPLAY HELPERS
    // =========================================================

    function displayName(user, allowAlias = true) {
        if (!user) {
            return "Пользователь";
        }

        if (allowAlias && user.alias?.trim()) {
            return user.alias.trim();
        }

        return user.display_name?.trim() ||
            user.username ||
            "Пользователь";
    }

    function initials(user) {
        const name = displayName(user);

        const parts = name
            .split(/\s+/)
            .filter(Boolean);

        if (parts.length >= 2) {
            return (
                Array.from(parts[0])[0] +
                Array.from(parts[1])[0]
            ).toUpperCase();
        }

        return Array.from(name)
            .slice(0, 2)
            .join("")
            .toUpperCase();
    }

    function avatarGradient(user) {
        const gradients = [
            ["#9272ff", "#6241bc"],
            ["#ae80e6", "#6c4ac7"],
            ["#bc8bd8", "#8054c7"],
            ["#8675dc", "#4f3da1"],
            ["#7295eb", "#5a52b5"],
            ["#b67bcc", "#794a9e"],
            ["#9476d9", "#664ea4"],
            ["#a879ef", "#6e46bf"],
            ["#bc77ae", "#8050a0"],
            ["#7589c9", "#554690"]
        ];

        const source = String(
            user?.id ||
            user?.username ||
            "zero"
        );

        let hash = 0;

        for (let i = 0; i < source.length; i++) {
            hash = (
                hash * 31 +
                source.charCodeAt(i)
            ) >>> 0;
        }

        const colors =
            gradients[hash % gradients.length];

        return `linear-gradient(
            135deg,
            ${colors[0]},
            ${colors[1]}
        )`;
    }

    function validImageData(input) {
        return typeof input === "string" &&
            /^data:image\/(?:jpeg|png|webp);base64,[a-zA-Z0-9+/=]+$/
                .test(input);
    }

    function renderAvatar(
        target,
        user,
        options = {}
    ) {
        const element = dialogElement(target);

        if (!element) {
            return;
        }

        const {
            saved = false,
            ring = true
        } = options;

        const existingDot =
            element.querySelector(".online-dot");

        element.replaceChildren();

        element.style.backgroundImage = "";
        element.style.backgroundColor = "";
        element.style.boxShadow = "";

        element.style.overflow = "hidden";

        if (saved) {
            element.style.backgroundImage =
                "linear-gradient(135deg, #b695ff, #6744c8)";

            const symbol = create(
                "span",
                "avatar-initials",
                "★"
            );

            element.appendChild(symbol);

            return;
        }

        element.style.backgroundImage =
            avatarGradient(user);

        const fallback = () => {
            const label = create(
                "span",
                "avatar-initials",
                initials(user)
            );

            element.appendChild(label);
        };

        if (validImageData(user?.avatar_data)) {
            const image = create("img");

            image.alt = displayName(user);
            image.decoding = "async";
            image.draggable = false;

            image.style.width = "100%";
            image.style.height = "100%";
            image.style.objectFit = "cover";

            image.addEventListener(
                "error",
                () => {
                    image.remove();
                    fallback();
                },
                { once: true }
            );

            image.src = user.avatar_data;

            element.appendChild(image);
        } else {
            fallback();
        }

        if (ring && user) {
            const width = clamp(
                Number(user.avatar_ring_width) || 0,
                0,
                12
            );

            const opacity = clamp(
                Number(
                    user.avatar_ring_opacity ?? 1
                ),
                0,
                1
            );

            const color = safeColor(
                user.avatar_ring_color,
                "#8064bd"
            );

            if (width > 0) {
                element.style.boxShadow =
                    `0 0 0 ${width}px ${
                        rgba(color, opacity)
                    }`;
            }
        }

        if (existingDot) {
            element.appendChild(existingDot);
        }

        element.setAttribute(
            "aria-label",
            displayName(user)
        );
    }

    function renderCover(target, user) {
        const element = dialogElement(target);

        if (!element) {
            return;
        }

        if (validImageData(user?.cover_data)) {
            element.style.backgroundImage =
                `url("${user.cover_data}")`;

            element.style.backgroundSize = "cover";
            element.style.backgroundPosition = "center";
        } else {
            element.style.backgroundImage =
                "linear-gradient(135deg, #49376e, #8562bd, #38284e)";

            element.style.backgroundSize = "";
            element.style.backgroundPosition = "";
        }
    }

    function presenceInfo(user) {
        if (!user) {
            return {
                text: "",
                online: false,
                color: "#a69bbd"
            };
        }

        const online = bool(user.is_online);

        const custom = bool(
            state.profile?.show_custom_statuses,
            true
        );

        if (user.blocked_me || user.blocked_by_me) {
            return {
                text: "Недоступен",
                online: false,
                color: "#a69bbd"
            };
        }

        if (online) {
            return {
                text: custom && user.online_text
                    ? user.online_text
                    : "В сети",

                online: true,

                color: safeColor(
                    user.online_color,
                    "#62dfa0"
                )
            };
        }

        let offlineText = "Не в сети";

        if (custom && user.offline_text) {
            offlineText = user.offline_text;
        } else if (user.last_seen) {
            const date = parseDate(user.last_seen);

            if (date) {
                const difference = Math.max(
                    0,
                    Date.now() - date.getTime()
                );

                if (difference < 90000) {
                    offlineText = "Был(а) недавно";
                } else if (difference < 3600000) {
                    const minutes = Math.floor(
                        difference / 60000
                    );

                    offlineText =
                        `Был(а) ${minutes} мин. назад`;
                } else if (
                    dayKey(date) === dayKey(new Date())
                ) {
                    offlineText =
                        `Был(а) сегодня в ${formatTime(date)}`;
                } else {
                    offlineText =
                        `Был(а) ${dayLabel(date)} в ${
                            formatTime(date)
                        }`;
                }
            }
        }

        return {
            text: offlineText,
            online: false,
            color: safeColor(
                user.offline_color,
                "#a69bbd"
            )
        };
    }

    function renderPresence(target, user) {
        const element = dialogElement(target);

        if (!element) {
            return;
        }

        const info = presenceInfo(user);

        element.textContent = info.text;
        element.style.color = info.color;

        element.classList.toggle(
            "online",
            info.online
        );
    }

    Object.assign(ZERO, {
        displayName,
        initials,
        avatarGradient,
        validImageData,
        renderAvatar,
        renderCover,
        presenceInfo,
        renderPresence
    });

    // =========================================================
    // 13. AUTHENTICATION SCREENS
    // =========================================================

    let currentAuthPanel = "login";

    let resendTimer = null;
    let resendDeadline = 0;

    function authError(message) {
        hide("authSuccess");

        text("authError", message);

        visible(
            "authError",
            Boolean(message)
        );
    }

    function authSuccess(message) {
        hide("authError");

        text("authSuccess", message);

        visible(
            "authSuccess",
            Boolean(message)
        );
    }

    function clearAuthMessages() {
        hide("authError");
        hide("authSuccess");

        text("authError", "");
        text("authSuccess", "");
    }

    function showAuthPanel(panel = "login") {
        const panels = [
            "login",
            "signup",
            "verify",
            "forgot",
            "reset"
        ];

        if (!panels.includes(panel)) {
            panel = "login";
        }

        currentAuthPanel = panel;

        clearAuthMessages();

        panels.forEach((name) => {
            visible(
                `${name}Panel`,
                name === panel
            );
        });

        $$("[data-auth]").forEach((button) => {
            button.classList.toggle(
                "active",
                button.dataset.auth === panel
            );
        });

        if (panel !== "verify") {
            stopResendCountdown();
        }

        const focusIds = {
            login: "loginUsername",
            signup: "signupUsername",
            verify: "verifyCode",
            forgot: "forgotEmail",
            reset: "resetPassword"
        };

        if (!isMobile()) {
            focusInput(focusIds[panel]);
        }
    }

    function showAuthentication(panel = "login") {
        hide("appScreen");

        show("authScreen");

        closeMenus();
        closeAllDialogs();

        showAuthPanel(panel);

        document.body.classList.remove(
            "authenticated"
        );
    }

    function showApplication() {
        hide("authScreen");

        show("appScreen");

        document.body.classList.add(
            "authenticated"
        );

        clearAuthMessages();
    }

    function validateEmail(email) {
        return (
            email.length <= 254 &&
            /^[^\s@]+@[^\s@]+\.[^\s@]+$/
                .test(email)
        );
    }

    function validateUsername(username) {
        return /^[A-Za-z0-9_]{3,32}$/
            .test(username);
    }

    function validateNewPassword(
        password,
        repeat
    ) {
        if (password.length < 8) {
            return "Пароль должен содержать минимум 8 символов.";
        }

        if (password.length > 200) {
            return "Пароль слишком длинный.";
        }

        if (password !== repeat) {
            return "Пароли не совпадают.";
        }

        return "";
    }

    function stopResendCountdown() {
        clearInterval(resendTimer);

        resendTimer = null;
    }

    function startResendCountdown(seconds = 60) {
        stopResendCountdown();

        const button = $("resendSignupCode");

        if (!button) {
            return;
        }

        resendDeadline = Date.now() +
            Math.max(0, Number(seconds) || 0) * 1000;

        function update() {
            const remaining = Math.max(
                0,
                Math.ceil(
                    (resendDeadline - Date.now()) / 1000
                )
            );

            if (remaining <= 0) {
                stopResendCountdown();

                button.disabled = false;

                button.textContent =
                    "Отправить код повторно";

                return;
            }

            button.disabled = true;

            button.textContent =
                `Отправить повторно через ${remaining} с`;
        }

        update();

        if (resendDeadline > Date.now()) {
            resendTimer = setInterval(
                update,
                500
            );
        }
    }

    function clearSensitiveInputs() {
        [
            "loginPassword",
            "signupPassword",
            "signupPasswordRepeat",
            "verifyCode",
            "resetPassword",
            "resetPasswordRepeat",
            "bindingPassword",
            "bindingCode"
        ].forEach((id) => {
            setValue(id, "");
        });
    }

    function parseRecoveryLink() {
        const hash = window.location.hash
            .replace(/^#/, "");

        if (!hash) {
            return null;
        }

        const params = new URLSearchParams(hash);

        const token = params.get("reset");

        if (!token) {
            return null;
        }

        try {
            history.replaceState(
                null,
                "",
                window.location.pathname +
                window.location.search
            );
        } catch {
            // The reset token stays in memory only.
        }

        if (token.length > 1024) {
            return null;
        }

        return token;
    }

    Object.assign(ZERO, {
        showAuthPanel,
        showAuthentication,
        showApplication,
        validateEmail,
        validateUsername
    });

    // =========================================================
    // 14. LOGIN
    // =========================================================

    async function handleLogin(event) {
        event.preventDefault();

        const form = event.currentTarget;

        const button = submitButton(form);

        if (button?.dataset.busy === "1") {
            return;
        }

        clearAuthMessages();

        const username = value("loginUsername")
            .trim()
            .replace(/^@/, "");

        const password = value("loginPassword");

        if (!username || !password) {
            authError(
                "Введите логин или почту и пароль."
            );

            return;
        }

        setBusy(button, true);

        try {
            const result = await post(
                "/api/login",
                {
                    username,
                    password
                },
                {
                    auth: false
                }
            );

            await acceptSession(result);

            setValue("loginPassword", "");
        } catch (error) {
            if (error.name !== "AbortError") {
                authError(
                    getErrorMessage(error)
                );
            }
        } finally {
            setBusy(button, false);
        }
    }

    // =========================================================
    // 15. REGISTRATION
    // =========================================================

    async function requestSignup(data) {
        const result = await post(
            "/api/signup/start",
            {
                username: data.username,
                email: data.email,
                password: data.password
            },
            {
                auth: false,
                timeout: 60000
            }
        );

        if (!result.ticket) {
            throw new APIError(
                "Сервер не вернул данные подтверждения."
            );
        }

        state.signup = {
            username: data.username,
            email: data.email,
            password: data.password,

            ticket: result.ticket,

            expiresAt: Date.now() +
                Number(result.expires_in || 600) *
                1000
        };

        text(
            "verifyEmail",
            data.email
        );

        setValue("verifyCode", "");

        showAuthPanel("verify");

        authSuccess(
            result.message ||
            "Код подтверждения отправлен на почту."
        );

        startResendCountdown(
            result.resend_after ?? 60
        );

        focusInput("verifyCode");
    }

    async function handleSignup(event) {
        event.preventDefault();

        const button = submitButton(
            event.currentTarget
        );

        if (button?.dataset.busy === "1") {
            return;
        }

        clearAuthMessages();

        const username = value("signupUsername")
            .trim()
            .replace(/^@/, "");

        const email = value("signupEmail")
            .trim()
            .toLowerCase();

        const password = value(
            "signupPassword"
        );

        const repeat = value(
            "signupPasswordRepeat"
        );

        if (!validateUsername(username)) {
            authError(
                "Логин должен содержать от 3 до 32 символов: латинские буквы, цифры или _."
            );

            return;
        }

        if (!validateEmail(email)) {
            authError(
                "Введите правильный адрес электронной почты."
            );

            return;
        }

        const passwordError = validateNewPassword(
            password,
            repeat
        );

        if (passwordError) {
            authError(passwordError);
            return;
        }

        setBusy(button, true);

        try {
            await requestSignup({
                username,
                email,
                password
            });

            setValue("signupPassword", "");
            setValue("signupPasswordRepeat", "");
        } catch (error) {
            if (error.name !== "AbortError") {
                authError(
                    getErrorMessage(error)
                );
            }
        } finally {
            setBusy(button, false);
        }
    }

    async function resendSignup() {
        const button = $("resendSignupCode");

        if (
            !state.signup ||
            button?.disabled ||
            button?.dataset.busy === "1"
        ) {
            return;
        }

        if (Date.now() < resendDeadline) {
            return;
        }

        clearAuthMessages();

        setBusy(button, true);

        let countdown = 0;

        try {
            const data = {
                username: state.signup.username,
                email: state.signup.email,
                password: state.signup.password
            };

            await requestSignup(data);

            countdown = Math.ceil(
                (resendDeadline - Date.now()) / 1000
            );
        } catch (error) {
            if (error.name !== "AbortError") {
                authError(
                    getErrorMessage(error)
                );
            }

            if (error.status === 429) {
                countdown = Number(
                    error.data?.retry_after || 60
                );
            }
        } finally {
            setBusy(button, false);

            if (countdown > 0) {
                startResendCountdown(countdown);
            }
        }
    }

    async function handleVerifySignup(event) {
        event.preventDefault();

        const button = submitButton(
            event.currentTarget
        );

        if (button?.dataset.busy === "1") {
            return;
        }

        clearAuthMessages();

        if (!state.signup?.ticket) {
            showAuthPanel("signup");

            authError(
                "Начните регистрацию заново."
            );

            return;
        }

        const code = value("verifyCode")
            .replace(/\D/g, "");

        if (!/^\d{6}$/.test(code)) {
            authError(
                "Введите шестизначный код из письма."
            );

            return;
        }

        setBusy(button, true);

        try {
            const result = await post(
                "/api/signup/verify",
                {
                    email: state.signup.email,
                    ticket: state.signup.ticket,
                    code
                },
                {
                    auth: false
                }
            );

            stopResendCountdown();

            state.signup = null;

            clearSensitiveInputs();

            await acceptSession(result);

            toast(
                "Добро пожаловать в ZERO!",
                "success"
            );
        } catch (error) {
            if (error.name === "AbortError") {
                return;
            }

            let message = getErrorMessage(error);

            const attempts = error.data?.attempts_left;

            if (
                Number.isInteger(attempts) &&
                attempts > 0
            ) {
                message +=
                    ` Осталось попыток: ${attempts}.`;
            }

            authError(message);

            setValue("verifyCode", "");

            focusInput("verifyCode");
        } finally {
            setBusy(button, false);
        }
    }

    // =========================================================
    // 16. PASSWORD RECOVERY
    // =========================================================

    async function handleForgotPassword(event) {
        event.preventDefault();

        const button = submitButton(
            event.currentTarget
        );

        if (button?.dataset.busy === "1") {
            return;
        }

        clearAuthMessages();

        const email = value("forgotEmail")
            .trim()
            .toLowerCase();

        if (!validateEmail(email)) {
            authError(
                "Введите правильный адрес электронной почты."
            );

            return;
        }

        setBusy(button, true);

        try {
            const result = await post(
                "/api/password/forgot",
                { email },
                {
                    auth: false,
                    timeout: 60000
                }
            );

            authSuccess(
                result.message ||
                "Если аккаунт существует, на почту отправлена ссылка для восстановления."
            );
        } catch (error) {
            if (error.name !== "AbortError") {
                authError(
                    getErrorMessage(error)
                );
            }
        } finally {
            setBusy(button, false);
        }
    }

    async function handleResetPassword(event) {
        event.preventDefault();

        const button = submitButton(
            event.currentTarget
        );

        if (button?.dataset.busy === "1") {
            return;
        }

        clearAuthMessages();

        if (!state.resetToken) {
            authError(
                "Ссылка восстановления недействительна. Запросите новую."
            );

            return;
        }

        const password = value("resetPassword");

        const repeat = value(
            "resetPasswordRepeat"
        );

        const passwordError = validateNewPassword(
            password,
            repeat
        );

        if (passwordError) {
            authError(passwordError);
            return;
        }

        setBusy(button, true);

        try {
            await post(
                "/api/password/reset",
                {
                    token: state.resetToken,
                    password
                },
                {
                    auth: false
                }
            );

            state.resetToken = null;

            clearSensitiveInputs();

            clearLocalSession();

            showAuthentication("login");

            authSuccess(
                "Пароль изменён. Войдите с новым паролем."
            );
        } catch (error) {
            if (error.name !== "AbortError") {
                authError(
                    getErrorMessage(error)
                );
            }
        } finally {
            setBusy(button, false);
        }
    }

    // =========================================================
    // 17. AUTHENTICATION EVENTS
    // =========================================================

    function initAuthentication() {
        listen(
            "loginForm",
            "submit",
            handleLogin
        );

        listen(
            "signupForm",
            "submit",
            handleSignup
        );

        listen(
            "verifyForm",
            "submit",
            handleVerifySignup
        );

        listen(
            "forgotForm",
            "submit",
            handleForgotPassword
        );

        listen(
            "resetForm",
            "submit",
            handleResetPassword
        );

        listen(
            "resendSignupCode",
            "click",
            resendSignup
        );

        $$("[data-auth]").forEach((button) => {
            button.addEventListener(
                "click",
                (event) => {
                    event.preventDefault();

                    const target =
                        button.dataset.auth;

                    if (
                        currentAuthPanel === "verify" &&
                        target !== "verify"
                    ) {
                        state.signup = null;

                        setValue("verifyCode", "");
                    }

                    if (target !== "reset") {
                        state.resetToken = null;
                    }

                    showAuthPanel(target);
                }
            );
        });

        $$("[data-toggle-password]")
            .forEach((button) => {
                button.addEventListener(
                    "click",
                    (event) => {
                        event.preventDefault();

                        const target = $(
                            button.dataset.togglePassword
                        );

                        if (!target) {
                            return;
                        }

                        const reveal =
                            target.type === "password";

                        target.type = reveal
                            ? "text"
                            : "password";

                        button.classList.toggle(
                            "active",
                            reveal
                        );

                        button.setAttribute(
                            "aria-pressed",
                            String(reveal)
                        );

                        button.setAttribute(
                            "aria-label",
                            reveal
                                ? "Скрыть пароль"
                                : "Показать пароль"
                        );
                    }
                );
            });

        [
            "verifyCode",
            "bindingCode"
        ].forEach((id) => {
            listen(id, "input", (event) => {
                event.target.value =
                    event.target.value
                        .replace(/\D/g, "")
                        .slice(0, 6);
            });
        });
    }

    // =========================================================
    // 18. SESSION MANAGEMENT
    // =========================================================

    function saveToken(token) {
        state.token = token;

        const saved = storage.set(
            TOKEN_KEY,
            token
        );

        if (!saved) {
            toast(
                "Браузер не разрешил сохранить вход. После перезагрузки потребуется повторная авторизация.",
                "info",
                6000
            );
        }
    }

    function preferencesKey() {
        return `zero_preferences_${
            state.me?.id || "guest"
        }`;
    }

    function loadPreferences() {
        const saved = storage.json(
            preferencesKey(),
            {}
        );

        state.preferences = {
            browserNotifications: false,
            notificationSound: true,
            ...(
                saved &&
                typeof saved === "object" &&
                !Array.isArray(saved)
                    ? saved
                    : {}
            )
        };

        setChecked(
            "browserNotifications",
            state.preferences.browserNotifications
        );

        setChecked(
            "notificationSound",
            state.preferences.notificationSound
        );
    }

    function savePreferences() {
        if (!state.me?.id) {
            return;
        }

        storage.saveJSON(
            preferencesKey(),
            state.preferences
        );
    }

    function clearLocalSession() {
        state.sessionGeneration += 1;

        abortAllRequests();

        stopResendCountdown();

        stopPresence();
        stopNotifications();

        emit("session:clear", {});

        state.token = null;
        state.me = null;
        state.profile = null;
        state.email = null;
        state.privacy = null;

        state.authenticated = false;

        state.activePeer = null;
        state.activeProfile = null;

        state.chats = [];
        state.saved = null;

        state.signup = null;
        state.resetToken = null;

        state.notificationCursor = null;

        state.preferences = {};
        state.animations = {};

        state.currentSection = "chats";
        state.currentFilter = "all";

        state.loading = 0;

        storage.remove(TOKEN_KEY);

        clearSensitiveInputs();

        closeMenus();
        closeAllDialogs();

        clear("chatList");
        clear("messagesList");
        clear("userSearchResults");
        clear("favoritesList");
        clear("blockedUsersList");

        [
            "myAvatarButton",
            "sidebarAvatar",
            "settingsAvatar",
            "profileAvatar",
            "chatAvatar"
        ].forEach(clear);

        [
            "sidebarMyName",
            "sidebarMyUsername",
            "settingsName",
            "settingsUsername",
            "profileName",
            "profileUsername",
            "profileBio",
            "profileStatus",
            "chatName",
            "chatStatus"
        ].forEach((id) => text(id, ""));

        setValue("messageInput", "");
        setValue("globalSearch", "");

        hide("conversation");
        hide("globalLoader");
        hide("totalUnread");

        show("welcomeScreen");

        $("appScreen")?.classList.remove(
            "chat-open"
        );

        document.body.classList.remove(
            "authenticated",
            "animations-disabled"
        );

        document.title = "ZERO — Aurora";
    }

    function expireSession() {
        if (!state.token && !state.authenticated) {
            return;
        }

        clearLocalSession();

        showAuthentication("login");

        authError(
            "Сессия завершена. Войдите в аккаунт снова."
        );
    }

    async function acceptSession(result) {
        if (
            !result?.token ||
            !result?.user?.id
        ) {
            throw new APIError(
                "Не удалось получить данные аккаунта."
            );
        }

        if (state.authenticated || state.token) {
            clearLocalSession();
        }

        state.sessionGeneration += 1;

        saveToken(result.token);

        state.me = result.user;

        state.authenticated = true;

        state.signup = null;
        state.resetToken = null;

        clearSensitiveInputs();

        await startAuthenticatedApp();
    }

    async function restoreSession() {
        if (!state.token) {
            showAuthentication("login");

            return false;
        }

        try {
            const result = await get(
                "/api/session",
                {
                    timeout: 15000
                }
            );

            if (!result?.user?.id) {
                throw new APIError(
                    "Недействительная сессия.",
                    401
                );
            }

            state.me = result.user;

            state.authenticated = true;

            await startAuthenticatedApp();

            return true;
        } catch (error) {
            if (error.name === "AbortError") {
                return false;
            }

            if (error.status === 401) {
                if (state.token) {
                    expireSession();
                }

                return false;
            }

            showAuthentication("login");

            authError(
                "Не удалось восстановить подключение. Проверьте интернет и повторите попытку."
            );

            return false;
        }
    }

    async function logout(allDevices = false) {
        const accepted = await confirmAction(
            allDevices
                ? "Выйти на всех устройствах?"
                : "Выйти из аккаунта?",

            allDevices
                ? "Все активные сеансы будут завершены. Для входа понадобится пароль."
                : "Ваши сообщения и файлы останутся в аккаунте.",

            allDevices
                ? "Выйти везде"
                : "Выйти",

            true
        );

        if (!accepted) {
            return;
        }

        const button = $(
            allDevices
                ? "logoutAllButton"
                : "logoutButton"
        );

        setBusy(button, true);

        try {
            if (state.token) {
                await post(
                    allDevices
                        ? "/api/logout/all"
                        : "/api/logout",
                    {}
                );
            }

            clearLocalSession();

            showAuthentication("login");

            authSuccess(
                allDevices
                    ? "Все сеансы завершены."
                    : "Вы вышли из аккаунта."
            );
        } catch (error) {
            if (error.status === 401) {
                return;
            }

            if (error.name === "AbortError") {
                return;
            }

            if (allDevices) {
                reportError(error);
            } else {
                const localOnly = await confirmAction(
                    "Нет связи с сервером",
                    "Можно выйти только на этом устройстве. Сеанс на сервере не будет завершён.",
                    "Выйти локально",
                    true
                );

                if (localOnly) {
                    clearLocalSession();
                    showAuthentication("login");

                    authSuccess(
                        "Данные входа удалены с устройства."
                    );
                }
            }
        } finally {
            setBusy(button, false);
        }
    }

    Object.assign(ZERO, {
        acceptSession,
        restoreSession,
        expireSession,
        clearLocalSession,
        logout,
        loadPreferences,
        savePreferences
    });

    // =========================================================
    // 19. APPLICATION START AFTER LOGIN
    // =========================================================

    async function startAuthenticatedApp() {
        if (!state.authenticated || !state.me) {
            return;
        }

        const generation =
            state.sessionGeneration;

        loadPreferences();

        showApplication();

        state.currentSection = "chats";
        state.currentFilter = "all";

        show("sidebarLoading");

        hide("sidebarEmpty");

        renderOwnProfile();

        setConnection(navigator.onLine);

        const results = await Promise.allSettled([
            loadOwnProfile(),
            loadEmail(),
            loadPrivacy()
        ]);

        if (
            !state.authenticated ||
            generation !== state.sessionGeneration
        ) {
            return;
        }

        for (const result of results) {
            if (
                result.status === "rejected" &&
                result.reason?.name !== "AbortError" &&
                result.reason?.status !== 401
            ) {
                console.warn(
                    "ZERO: не удалось загрузить часть настроек.",
                    result.reason?.message
                );
            }
        }

        renderOwnProfile();

        applyAnimations();

        startPresence();
        startNotifications();

        const modules = [
            ZERO.themes,
            ZERO.media,
            ZERO.chat
        ];

        for (const module of modules) {
            if (
                !state.authenticated ||
                generation !== state.sessionGeneration
            ) {
                return;
            }

            if (typeof module?.start !== "function") {
                continue;
            }

            try {
                await module.start();
            } catch (error) {
                if (error.name !== "AbortError") {
                    reportError(error);
                }
            }
        }

        if (
            generation !== state.sessionGeneration ||
            !state.authenticated
        ) {
            return;
        }

        if (!ZERO.chat) {
            hide("sidebarLoading");

            show("sidebarEmpty");
        }

        emit("session:ready", {
            user: state.me,
            profile: state.profile
        });
    }

    ZERO.startAuthenticatedApp =
        startAuthenticatedApp;

    // =========================================================
    // 20. NAVIGATION
    // =========================================================

    function markNavigation(section) {
        state.currentSection = section;

        const selectors = [
            ".rail-button[data-action]",
            "#mobileNavigation [data-action]"
        ];

        $$(selectors.join(",")).forEach((button) => {
            const active =
                button.dataset.action === section;

            button.classList.toggle(
                "active",
                active
            );

            if (active) {
                button.setAttribute(
                    "aria-current",
                    "page"
                );
            } else {
                button.removeAttribute(
                    "aria-current"
                );
            }
        });
    }

    function openChat(peerId, options = {}) {
        const id = Number(peerId);

        if (!Number.isInteger(id) || id <= 0) {
            toast(
                "Неверный пользователь.",
                "error"
            );

            return;
        }

        if (typeof ZERO.chat?.open !== "function") {
            toast(
                "Модуль чатов ещё не подключён.",
                "info"
            );

            return;
        }

        return ZERO.chat.open(id, options);
    }

    function mobileBack() {
        if (typeof ZERO.chat?.back === "function") {
            return ZERO.chat.back();
        }

        $("appScreen")?.classList.remove(
            "chat-open"
        );

        closeMenus();
    }

    async function navigate(action, source = null) {
        if (!state.authenticated) {
            return;
        }

        if (action !== "main-menu") {
            closeMenus();
        }

        switch (action) {
            case "chats":
                markNavigation("chats");

                if (isMobile()) {
                    mobileBack();
                }

                await ZERO.chat?.section?.("chats");

                break;

            case "contacts":
            case "new-chat":
                markNavigation("contacts");

                closeAllDialogs();

                if (isMobile()) {
                    mobileBack();
                }

                await ZERO.chat?.section?.("contacts");

                focusInput("globalSearch");

                break;

            case "saved":
                markNavigation("saved");

                closeAllDialogs();

                await openChat(state.me.id);

                break;

            case "favorites":
                markNavigation("favorites");

                if (ZERO.chat?.favorites) {
                    await ZERO.chat.favorites();
                } else {
                    toast(
                        "Модуль избранного ещё не подключён."
                    );
                }

                break;

            case "archive":
                markNavigation("archive");

                if (isMobile()) {
                    mobileBack();
                }

                await ZERO.chat?.section?.("archive");

                break;

            case "themes":
                if (ZERO.themes?.open) {
                    await ZERO.themes.open("global");
                } else {
                    toast(
                        "Редактор тем ещё не подключён."
                    );
                }

                break;

            case "settings":
                openSettings();
                break;

            case "my-profile":
                await openProfile(state.me.id);
                break;

            case "edit-profile":
                await openEditProfile();
                break;

            case "email":
                await openEmailSettings();
                break;

            case "privacy":
                await openPrivacySettings();
                break;

            case "animations":
                openAnimationSettings();
                break;

            case "blocked":
                await openBlockedUsers();
                break;

            case "main-menu":
                togglePopup(
                    "mainMenu",
                    source || $("myAvatarButton")
                );

                break;

            case "logout":
                await logout(false);
                break;

            case "logout-all":
                await logout(true);
                break;

            default:
                emit("navigation", {
                    action,
                    source
                });
        }
    }

    function initNavigation() {
        document.addEventListener(
            "click",
            (event) => {
                const button = event.target.closest(
                    "[data-action]"
                );

                if (
                    !button ||
                    button.disabled ||
                    !state.authenticated
                ) {
                    return;
                }

                const action = button.dataset.action;

                if (!action) {
                    return;
                }

                event.preventDefault();

                navigate(
                    action,
                    button
                ).catch(reportError);
            }
        );

        listen(
            "logoutButton",
            "click",
            () => {
                if (
                    !$("logoutButton")
                        ?.hasAttribute("data-action")
                ) {
                    logout(false).catch(reportError);
                }
            }
        );

        listen(
            "logoutAllButton",
            "click",
            () => {
                if (
                    !$("logoutAllButton")
                        ?.hasAttribute("data-action")
                ) {
                    logout(true).catch(reportError);
                }
            }
        );

        const myAvatar = $("myAvatarButton");

        if (
            myAvatar &&
            !myAvatar.hasAttribute("data-action")
        ) {
            listen(
                myAvatar,
                "click",
                () => {
                    openProfile(
                        state.me?.id
                    ).catch(reportError);
                }
            );
        }

        const preview = $("settingsProfilePreview");

        if (
            preview &&
            !preview.hasAttribute("data-action")
        ) {
            listen(
                preview,
                "click",
                () => {
                    openEditProfile()
                        .catch(reportError);
                }
            );
        }
    }

    Object.assign(ZERO, {
        navigate,
        markNavigation,
        openChat,
        mobileBack
    });

    // =========================================================
    // END OF PART 1
    // PART 2 CONTINUES DIRECTLY BELOW
    // =========================================================
      // =========================================================
    // 21. CURRENT USER PROFILE
    // =========================================================

    async function loadOwnProfile() {
        if (!state.me?.id) {
            return null;
        }

        const result = await get(
            `/api/profile/${state.me.id}`
        );

        if (!result.profile) {
            throw new APIError(
                "Не удалось загрузить профиль."
            );
        }

        state.profile = result.profile;

        state.me = {
            ...state.me,
            id: result.profile.id,
            username: result.profile.username,
            display_name: result.profile.display_name
        };

        renderOwnProfile();

        emit("profile:updated", {
            profile: state.profile
        });

        return state.profile;
    }

    function renderOwnProfile() {
        const user = state.profile || state.me;

        if (!user) {
            return;
        }

        const name = displayName(user, false);

        const username = user.username
            ? `@${user.username}`
            : "";

        renderAvatar(
            "myAvatarButton",
            user
        );

        renderAvatar(
            "sidebarAvatar",
            user
        );

        renderAvatar(
            "settingsAvatar",
            user
        );

        text("sidebarMyName", name);
        text("sidebarMyUsername", username);

        text("settingsName", name);
        text("settingsUsername", username);

        const receipt = safeColor(
            user.receipt_read_color,
            "#c6a8ff"
        );

        document.documentElement.style.setProperty(
            "--receiptRead",
            receipt
        );

        document.documentElement.style.setProperty(
            "--receipt-read",
            receipt
        );

        if (state.email) {
            renderEmailState();
        }
    }

    async function updateMe(data) {
        const result = await put(
            "/api/me",
            data
        );

        if (result.profile) {
            state.profile = {
                ...state.profile,
                ...result.profile
            };

            state.me = {
                ...state.me,
                username: state.profile.username,
                display_name: state.profile.display_name
            };
        } else {
            await loadOwnProfile();
        }

        renderOwnProfile();
        applyAnimations();

        emit("profile:updated", {
            profile: state.profile
        });

        return state.profile;
    }

    Object.assign(ZERO, {
        loadOwnProfile,
        renderOwnProfile,
        updateMe
    });

    // =========================================================
    // 22. USER PROFILE WINDOW
    // =========================================================

    let profileRequestNumber = 0;

    function findChat(peerId) {
        return state.chats.find(
            (chat) => Number(chat.id) === Number(peerId)
        ) || null;
    }

    function setButtonLabel(id, label) {
        const button = $(id);

        if (!button) {
            return;
        }

        const labelElement = button.querySelector(
            ".button-label, .label, [data-label]"
        );

        if (labelElement) {
            labelElement.textContent = label;
        } else {
            button.textContent = label;
        }

        button.setAttribute(
            "aria-label",
            label
        );
    }

    function renderProfileWindow(profile) {
        if (!profile) {
            return;
        }

        const own =
            Number(profile.id) === Number(state.me?.id);

        const chat = findChat(profile.id);

        const blocked = bool(
            profile.blocked_by_me
        );

        renderCover(
            "profileCover",
            profile
        );

        renderAvatar(
            "profileAvatar",
            profile
        );

        text(
            "profileName",
            displayName(profile, false)
        );

        text(
            "profileUsername",
            profile.username
                ? `@${profile.username}`
                : ""
        );

        renderPresence(
            "profilePresence",
            profile
        );

        text(
            "profileStatus",
            profile.status || ""
        );

        text(
            "profileBio",
            profile.bio || ""
        );

        visible(
            "profileStatus",
            Boolean(profile.status)
        );

        visible(
            "profileBio",
            Boolean(profile.bio)
        );

        if (profile.created_at) {
            text(
                "profileCreatedAt",
                `В ZERO с ${formatDate(profile.created_at)}`
            );

            show("profileCreatedAt");
        } else {
            hide("profileCreatedAt");
        }

        visible("profileEdit", own);

        visible("profileWrite", !own);

        visible("profileAlias", !own);
        visible("profileMute", !own);

        visible("profileBlock", !own);

        visible(
            "profileGallery",
            own || !blocked
        );

        if ($("profileWrite")) {
            $("profileWrite").disabled =
                blocked || bool(profile.blocked_me);
        }

        setButtonLabel(
            "profileBlock",
            blocked
                ? "Разблокировать"
                : "Заблокировать"
        );

        setButtonLabel(
            "profileMute",
            bool(chat?.muted)
                ? "Включить уведомления"
                : "Отключить уведомления"
        );

        setButtonLabel(
            "profileAlias",
            chat?.alias
                ? `Имя в чатах: ${chat.alias}`
                : "Изменить имя в чатах"
        );

        $("profileBlock")?.classList.toggle(
            "danger",
            !blocked
        );
    }

    async function openProfile(peerId) {
        const id = Number(peerId);

        if (
            !Number.isInteger(id) ||
            id <= 0 ||
            !state.authenticated
        ) {
            return;
        }

        const requestNumber =
            ++profileRequestNumber;

        closeMenus();

        globalLoading(true);

        try {
            const result = await get(
                `/api/profile/${id}`
            );

            if (
                requestNumber !== profileRequestNumber ||
                !state.authenticated
            ) {
                return;
            }

            if (!result.profile) {
                throw new APIError(
                    "Профиль не найден."
                );
            }

            state.activeProfile = result.profile;

            if (id === Number(state.me.id)) {
                state.profile = result.profile;

                renderOwnProfile();
            }

            renderProfileWindow(
                state.activeProfile
            );

            openDialog("profileDialog");
        } finally {
            globalLoading(false);
        }
    }

    async function changeChatAlias(peerId) {
        const chat = findChat(peerId);

        const alias = await promptAction(
            "Имя пользователя",
            "Это имя будет видно только вам. Оставьте поле пустым, чтобы вернуть исходное имя.",
            chat?.alias || "",
            40
        );

        if (alias === null) {
            return;
        }

        const result = await patch(
            `/api/chats/${Number(peerId)}/settings`,
            {
                alias
            }
        );

        if (chat) {
            Object.assign(
                chat,
                result.settings || { alias }
            );
        }

        emit("chat:settings", {
            peerId: Number(peerId),
            settings: result.settings || { alias }
        });

        await ZERO.chat?.refresh?.();

        if (
            Number(state.activeProfile?.id) ===
            Number(peerId)
        ) {
            renderProfileWindow(
                state.activeProfile
            );
        }

        toast(
            alias
                ? "Имя изменено."
                : "Исходное имя восстановлено.",
            "success"
        );
    }

    async function toggleChatMute(peerId) {
        const id = Number(peerId);

        let chat = findChat(id);

        let muted;

        if (chat) {
            muted = !bool(chat.muted);
        } else {
            const result = await get(
                `/api/chats/${id}/settings`
            );

            muted = !bool(
                result.settings?.muted
            );
        }

        const result = await patch(
            `/api/chats/${id}/settings`,
            { muted }
        );

        if (chat) {
            Object.assign(
                chat,
                result.settings || { muted }
            );
        }

        emit("chat:settings", {
            peerId: id,
            settings: result.settings || { muted }
        });

        await ZERO.chat?.refresh?.();

        if (
            Number(state.activeProfile?.id) === id
        ) {
            renderProfileWindow(
                state.activeProfile
            );
        }

        toast(
            muted
                ? "Уведомления отключены."
                : "Уведомления включены.",
            "success"
        );
    }

    function initProfileWindow() {
        listen("profileWrite", "click", () => {
            const id = state.activeProfile?.id;

            if (!id) {
                return;
            }

            closeAllDialogs();

            Promise.resolve(openChat(id))
                .catch(reportError);
        });

        listen("profileEdit", "click", () => {
            openEditProfile()
                .catch(reportError);
        });

        listen("profileGallery", "click", () => {
            const id = state.activeProfile?.id;

            if (!id) {
                return;
            }

            if (!ZERO.media?.openGallery) {
                toast(
                    "Модуль галереи ещё не подключён."
                );

                return;
            }

            Promise.resolve(
                ZERO.media.openGallery(id)
            ).catch(reportError);
        });

        listen("profileAlias", "click", () => {
            const id = state.activeProfile?.id;

            if (id) {
                changeChatAlias(id)
                    .catch(reportError);
            }
        });

        listen("profileMute", "click", () => {
            const id = state.activeProfile?.id;

            if (id) {
                toggleChatMute(id)
                    .catch(reportError);
            }
        });

        listen("profileBlock", "click", () => {
            const profile = state.activeProfile;

            if (!profile) {
                return;
            }

            changeBlock(
                profile.id,
                !bool(profile.blocked_by_me),
                displayName(profile)
            ).catch(reportError);
        });

        listen("profileDialog", "close", () => {
            profileRequestNumber += 1;
            state.activeProfile = null;
        });
    }

    Object.assign(ZERO, {
        findChat,
        openProfile,
        renderProfileWindow,
        changeChatAlias,
        toggleChatMute
    });

    // =========================================================
    // 23. IMAGE PROCESSING
    // =========================================================

    function loadLocalImage(file) {
        return new Promise((resolve, reject) => {
            const address = URL.createObjectURL(file);

            const image = new Image();

            image.onload = () => {
                URL.revokeObjectURL(address);

                resolve(image);
            };

            image.onerror = () => {
                URL.revokeObjectURL(address);

                reject(
                    new APIError(
                        "Не удалось открыть изображение."
                    )
                );
            };

            image.src = address;
        });
    }

    async function compressImage(
        file,
        options = {}
    ) {
        const {
            maxLength = 200000,
            maxWidth = 720,
            maxHeight = 720,
            crop = null,
            quality = 0.91
        } = options;

        if (!(file instanceof Blob)) {
            throw new APIError(
                "Выберите изображение."
            );
        }

        const allowedTypes = [
            "image/jpeg",
            "image/png",
            "image/webp"
        ];

        if (!allowedTypes.includes(file.type)) {
            throw new APIError(
                "Поддерживаются JPG, PNG и WebP."
            );
        }

        if (file.size > 25 * 1024 * 1024) {
            throw new APIError(
                "Изображение превышает 25 МБ."
            );
        }

        const image = await loadLocalImage(file);

        let sourceWidth = image.naturalWidth;
        let sourceHeight = image.naturalHeight;

        if (!sourceWidth || !sourceHeight) {
            throw new APIError(
                "Изображение повреждено."
            );
        }

        if (
            sourceWidth * sourceHeight >
            80000000
        ) {
            throw new APIError(
                "Слишком большое разрешение изображения."
            );
        }

        let sourceX = 0;
        let sourceY = 0;

        if (crop === "square") {
            const size = Math.min(
                sourceWidth,
                sourceHeight
            );

            sourceX = Math.floor(
                (sourceWidth - size) / 2
            );

            sourceY = Math.floor(
                (sourceHeight - size) / 2
            );

            sourceWidth = size;
            sourceHeight = size;
        }

        const initialScale = Math.min(
            1,
            maxWidth / sourceWidth,
            maxHeight / sourceHeight
        );

        let width = Math.max(
            1,
            Math.round(sourceWidth * initialScale)
        );

        let height = Math.max(
            1,
            Math.round(sourceHeight * initialScale)
        );

        const canvas = document.createElement(
            "canvas"
        );

        const context = canvas.getContext("2d");

        if (!context) {
            throw new APIError(
                "Браузер не поддерживает обработку изображений."
            );
        }

        try {
            for (let resize = 0; resize < 10; resize++) {
                canvas.width = width;
                canvas.height = height;

                context.imageSmoothingEnabled = true;

                context.imageSmoothingQuality = "high";

                context.clearRect(
                    0,
                    0,
                    width,
                    height
                );

                context.drawImage(
                    image,

                    sourceX,
                    sourceY,

                    sourceWidth,
                    sourceHeight,

                    0,
                    0,

                    width,
                    height
                );

                for (
                    let currentQuality = quality;
                    currentQuality >= 0.40;
                    currentQuality -= 0.07
                ) {
                    let data = canvas.toDataURL(
                        "image/webp",
                        currentQuality
                    );

                    if (
                        !data.startsWith(
                            "data:image/webp;"
                        )
                    ) {
                        context.save();

                        context.globalCompositeOperation =
                            "destination-over";

                        context.fillStyle = "#211b30";

                        context.fillRect(
                            0,
                            0,
                            width,
                            height
                        );

                        context.restore();

                        data = canvas.toDataURL(
                            "image/jpeg",
                            currentQuality
                        );
                    }

                    if (
                        data.length <= maxLength &&
                        validImageData(data)
                    ) {
                        return data;
                    }
                }

                width = Math.max(
                    1,
                    Math.floor(width * 0.82)
                );

                height = Math.max(
                    1,
                    Math.floor(height * 0.82)
                );

                await sleep(0);
            }

            throw new APIError(
                "Не удалось уменьшить изображение. Выберите другой файл."
            );
        } finally {
            canvas.width = 1;
            canvas.height = 1;

            image.src = "";
        }
    }

    Object.assign(ZERO, {
        loadLocalImage,
        compressImage
    });

    // =========================================================
    // 24. EDIT PROFILE
    // =========================================================

    let editAvatarData = "";
    let editCoverData = "";

    let editGeneration = 0;

    let avatarProcessing = false;
    let coverProcessing = false;

    function updateProfilePreview() {
        const profile = {
            ...state.profile,

            display_name:
                value("editDisplayName") ||
                state.me?.username,

            avatar_data: editAvatarData,
            cover_data: editCoverData,

            avatar_ring_color: safeColor(
                value("editRingColor")
            ),

            avatar_ring_width: clamp(
                Number(value("editRingWidth")),
                0,
                12
            ),

            avatar_ring_opacity: readRingOpacity()
        };

        renderAvatar(
            "editAvatarPreview",
            profile
        );

        renderCover(
            "editCoverPreview",
            profile
        );
    }

    function readRingOpacity() {
        const element = $("editRingOpacity");

        if (!element) {
            return 1;
        }

        const maximum = Number(element.max || 1);

        const number = Number(element.value);

        return clamp(
            maximum > 1
                ? number / maximum
                : number,
            0,
            1
        );
    }

    function writeRingOpacity(opacity) {
        const element = $("editRingOpacity");

        if (!element) {
            return;
        }

        const maximum = Number(element.max || 1);

        const normalized = clamp(
            Number(opacity ?? 1),
            0,
            1
        );

        element.value = maximum > 1
            ? String(Math.round(normalized * maximum))
            : String(normalized);
    }

    async function openEditProfile() {
        if (!state.profile) {
            await loadOwnProfile();
        }

        const profile = state.profile;

        if (!profile) {
            return;
        }

        editGeneration += 1;

        avatarProcessing = false;
        coverProcessing = false;

        editAvatarData = profile.avatar_data || "";
        editCoverData = profile.cover_data || "";

        setValue(
            "editDisplayName",
            profile.display_name || ""
        );

        setValue(
            "editStatus",
            profile.status || ""
        );

        setValue(
            "editBio",
            profile.bio || ""
        );

        setValue(
            "editOnlineText",
            profile.online_text || ""
        );

        setValue(
            "editOfflineText",
            profile.offline_text || ""
        );

        setValue(
            "editOnlineColor",
            safeColor(
                profile.online_color,
                "#62dfa0"
            )
        );

        setValue(
            "editOfflineColor",
            safeColor(
                profile.offline_color,
                "#a69bbd"
            )
        );

        setChecked(
            "editShowCustomStatuses",
            bool(profile.show_custom_statuses, true)
        );

        setValue(
            "editRingColor",
            safeColor(
                profile.avatar_ring_color,
                "#8064bd"
            )
        );

        setValue(
            "editRingWidth",
            profile.avatar_ring_width ?? 0
        );

        writeRingOpacity(
            profile.avatar_ring_opacity ?? 1
        );

        setValue(
            "editReceiptColor",
            safeColor(
                profile.receipt_read_color,
                "#c6a8ff"
            )
        );

        setValue("avatarFile", "");
        setValue("coverFile", "");

        updateProfilePreview();

        openDialog("editProfileDialog");
    }

    async function selectProfileImage(
        file,
        kind
    ) {
        if (!file) {
            return;
        }

        const generation = editGeneration;

        const avatar = kind === "avatar";

        if (avatar) {
            if (avatarProcessing) {
                return;
            }

            avatarProcessing = true;
        } else {
            if (coverProcessing) {
                return;
            }

            coverProcessing = true;
        }

        const button = $(
            avatar
                ? "changeAvatar"
                : "changeCover"
        );

        setBusy(button, true);

        try {
            const data = await compressImage(
                file,
                avatar
                    ? {
                        maxLength: 200000,
                        maxWidth: 720,
                        maxHeight: 720,
                        crop: "square"
                    }
                    : {
                        maxLength: 800000,
                        maxWidth: 1920,
                        maxHeight: 1280
                    }
            );

            if (
                generation !== editGeneration ||
                !$("editProfileDialog")?.open
            ) {
                return;
            }

            if (avatar) {
                editAvatarData = data;
            } else {
                editCoverData = data;
            }

            updateProfilePreview();

            toast(
                avatar
                    ? "Аватар подготовлен. Нажмите «Сохранить»."
                    : "Обложка подготовлена. Нажмите «Сохранить».",
                "success"
            );
        } catch (error) {
            reportError(error);
        } finally {
            if (generation === editGeneration) {
                if (avatar) {
                    avatarProcessing = false;
                } else {
                    coverProcessing = false;
                }
            }

            setBusy(button, false);
        }
    }

    async function saveEditedProfile(event) {
        event.preventDefault();

        const button = submitButton(
            event.currentTarget
        );

        if (button?.dataset.busy === "1") {
            return;
        }

        if (avatarProcessing || coverProcessing) {
            toast(
                "Дождитесь обработки изображения."
            );

            return;
        }

        const data = {
            display_name:
                value("editDisplayName").trim(),

            status:
                value("editStatus").trim(),

            bio:
                value("editBio").trim(),

            online_text:
                value("editOnlineText").trim(),

            offline_text:
                value("editOfflineText").trim(),

            online_color: safeColor(
                value("editOnlineColor"),
                "#62dfa0"
            ),

            offline_color: safeColor(
                value("editOfflineColor"),
                "#a69bbd"
            ),

            show_custom_statuses:
                checked("editShowCustomStatuses"),

            avatar_ring_color: safeColor(
                value("editRingColor"),
                "#8064bd"
            ),

            avatar_ring_width: clamp(
                Math.round(
                    Number(value("editRingWidth"))
                ),
                0,
                12
            ),

            avatar_ring_opacity:
                readRingOpacity(),

            receipt_read_color: safeColor(
                value("editReceiptColor"),
                "#c6a8ff"
            )
        };

        if (
            editAvatarData !==
            (state.profile?.avatar_data || "")
        ) {
            data.avatar_data = editAvatarData;
        }

        if (
            editCoverData !==
            (state.profile?.cover_data || "")
        ) {
            data.cover_data = editCoverData;
        }

        if (Array.from(data.display_name).length > 32) {
            toast(
                "Имя не должно превышать 32 символа.",
                "error"
            );

            return;
        }

        if (Array.from(data.status).length > 60) {
            toast(
                "Статус не должен превышать 60 символов.",
                "error"
            );

            return;
        }

        if (Array.from(data.bio).length > 300) {
            toast(
                "Описание не должно превышать 300 символов.",
                "error"
            );

            return;
        }

        if (
            Array.from(data.online_text).length > 32 ||
            Array.from(data.offline_text).length > 32
        ) {
            toast(
                "Текст статуса не должен превышать 32 символа.",
                "error"
            );

            return;
        }

        setBusy(button, true);

        try {
            await updateMe(data);

            if (
                Number(state.activeProfile?.id) ===
                Number(state.me.id)
            ) {
                state.activeProfile = {
                    ...state.profile
                };

                renderProfileWindow(
                    state.activeProfile
                );
            }

            closeDialog("editProfileDialog");

            toast(
                "Профиль сохранён.",
                "success"
            );
        } catch (error) {
            reportError(error);
        } finally {
            setBusy(button, false);
        }
    }

    function initProfileEditor() {
        listen(
            "editProfileForm",
            "submit",
            saveEditedProfile
        );

        listen("changeAvatar", "click", (event) => {
            event.preventDefault();

            $("avatarFile")?.click();
        });

        listen("changeCover", "click", (event) => {
            event.preventDefault();

            $("coverFile")?.click();
        });

        listen("removeAvatar", "click", (event) => {
            event.preventDefault();

            if (avatarProcessing) {
                return;
            }

            editAvatarData = "";

            setValue("avatarFile", "");

            updateProfilePreview();
        });

        listen("removeCover", "click", (event) => {
            event.preventDefault();

            if (coverProcessing) {
                return;
            }

            editCoverData = "";

            setValue("coverFile", "");

            updateProfilePreview();
        });

        listen("avatarFile", "change", (event) => {
            const file = event.target.files?.[0];

            event.target.value = "";

            selectProfileImage(
                file,
                "avatar"
            );
        });

        listen("coverFile", "change", (event) => {
            const file = event.target.files?.[0];

            event.target.value = "";

            selectProfileImage(
                file,
                "cover"
            );
        });

        [
            "editDisplayName",
            "editRingColor",
            "editRingWidth",
            "editRingOpacity"
        ].forEach((id) => {
            listen(
                id,
                "input",
                updateProfilePreview
            );
        });

        listen("editProfileDialog", "close", () => {
            editGeneration += 1;

            editAvatarData = "";
            editCoverData = "";

            avatarProcessing = false;
            coverProcessing = false;

            setValue("avatarFile", "");
            setValue("coverFile", "");
        });
    }

    ZERO.openEditProfile = openEditProfile;

    // =========================================================
    // 25. SETTINGS
    // =========================================================

    function openSettings() {
        renderOwnProfile();

        renderEmailState();

        setChecked(
            "browserNotifications",
            Boolean(
                state.preferences.browserNotifications
            )
        );

        setChecked(
            "notificationSound",
            state.preferences.notificationSound !== false
        );

        openDialog("settingsDialog");
    }

    ZERO.openSettings = openSettings;

    // =========================================================
    // 26. PRIVACY
    // =========================================================

    async function loadPrivacy() {
        const result = await get(
            "/api/privacy"
        );

        state.privacy = result.privacy || {};

        return state.privacy;
    }

    function renderPrivacy() {
        const settings = state.privacy || {};

        setChecked(
            "privacyOnline",
            bool(settings.privacy_online, true)
        );

        setChecked(
            "privacyTyping",
            bool(settings.privacy_typing, true)
        );

        setChecked(
            "privacyReceipts",
            bool(settings.privacy_receipts, true)
        );

        setChecked(
            "privacyNotificationPreview",
            bool(settings.notification_preview, true)
        );
    }

    async function openPrivacySettings() {
        globalLoading(true);

        try {
            await loadPrivacy();

            renderPrivacy();

            openDialog("privacyDialog");
        } finally {
            globalLoading(false);
        }
    }

    async function savePrivacy(event) {
        event.preventDefault();

        const button = submitButton(
            event.currentTarget
        );

        if (button?.dataset.busy === "1") {
            return;
        }

        const data = {
            privacy_online:
                checked("privacyOnline"),

            privacy_typing:
                checked("privacyTyping"),

            privacy_receipts:
                checked("privacyReceipts"),

            notification_preview:
                checked("privacyNotificationPreview")
        };

        setBusy(button, true);

        try {
            const result = await put(
                "/api/privacy",
                data
            );

            state.privacy = result.privacy || data;

            if (state.profile) {
                Object.assign(
                    state.profile,
                    state.privacy
                );
            }

            emit("privacy:updated", {
                privacy: state.privacy
            });

            if (!data.privacy_typing) {
                await ZERO.chat?.stopTyping?.();
            }

            closeDialog("privacyDialog");

            toast(
                "Настройки конфиденциальности сохранены.",
                "success"
            );
        } catch (error) {
            reportError(error);
        } finally {
            setBusy(button, false);
        }
    }

    function initPrivacy() {
        listen(
            "privacyForm",
            "submit",
            savePrivacy
        );
    }

    Object.assign(ZERO, {
        loadPrivacy,
        renderPrivacy,
        openPrivacySettings
    });

    // =========================================================
    // 27. EMAIL BINDING
    // =========================================================

    let emailPendingAddress = "";

    let emailResendDeadline = 0;

    function renderEmailState() {
        const email = state.email;

        if (!email) {
            text(
                "settingsEmailState",
                "Загрузка данных почты…"
            );

            return;
        }

        if (bool(email.verified)) {
            text(
                "settingsEmailState",
                email.email
                    ? `${email.email} · Подтверждена`
                    : "Почта подтверждена"
            );

            text(
                "emailCurrent",
                `Подтверждённая почта: ${
                    email.email || ""
                }`
            );
        } else {
            text(
                "settingsEmailState",
                "Почта не подтверждена"
            );

            text(
                "emailCurrent",
                "Привяжите электронную почту, чтобы восстановить доступ к аккаунту при утере пароля."
            );
        }
    }

    async function loadEmail() {
        const result = await get(
            "/api/email"
        );

        state.email = {
            email: result.email || "",
            verified: bool(result.verified)
        };

        renderEmailState();

        return state.email;
    }

    async function openEmailSettings() {
        globalLoading(true);

        try {
            await loadEmail();

            const verified = bool(
                state.email?.verified
            );

            setValue(
                "bindingEmail",
                emailPendingAddress ||
                state.email?.email ||
                ""
            );

            setValue("bindingPassword", "");
            setValue("bindingCode", "");

            visible(
                "emailBindingForm",
                !verified
            );

            visible(
                "emailCodeForm",
                !verified &&
                Boolean(emailPendingAddress)
            );

            renderEmailState();

            openDialog("emailDialog");
        } finally {
            globalLoading(false);
        }
    }

    async function handleEmailBinding(event) {
        event.preventDefault();

        const button = submitButton(
            event.currentTarget
        );

        if (button?.dataset.busy === "1") {
            return;
        }

        const email = value("bindingEmail")
            .trim()
            .toLowerCase();

        const password = value(
            "bindingPassword"
        );

        if (!validateEmail(email)) {
            toast(
                "Введите правильную электронную почту.",
                "error"
            );

            return;
        }

        if (!password) {
            toast(
                "Введите текущий пароль от аккаунта.",
                "error"
            );

            return;
        }

        if (Date.now() < emailResendDeadline) {
            const remaining = Math.ceil(
                (emailResendDeadline - Date.now()) /
                1000
            );

            toast(
                `Повторная отправка через ${remaining} с.`
            );

            return;
        }

        setBusy(button, true);

        try {
            const result = await post(
                "/api/email/start",
                {
                    email,
                    password
                },
                {
                    timeout: 60000
                }
            );

            emailPendingAddress = email;

            emailResendDeadline = Date.now() +
                Number(result.resend_after || 60) *
                1000;

            setValue("bindingPassword", "");
            setValue("bindingCode", "");

            show("emailCodeForm");

            text(
                "emailCurrent",
                `Код подтверждения отправлен на ${email}.`
            );

            focusInput("bindingCode");

            toast(
                result.message ||
                "Код отправлен на почту.",
                "success"
            );
        } catch (error) {
            if (error.status === 429) {
                emailResendDeadline = Date.now() +
                    Number(
                        error.data?.retry_after || 60
                    ) * 1000;
            }

            reportError(error);
        } finally {
            setBusy(button, false);
        }
    }

    async function verifyBoundEmail(event) {
        event.preventDefault();

        const button = submitButton(
            event.currentTarget
        );

        if (button?.dataset.busy === "1") {
            return;
        }

        const code = value("bindingCode")
            .replace(/\D/g, "");

        if (!/^\d{6}$/.test(code)) {
            toast(
                "Введите шестизначный код.",
                "error"
            );

            return;
        }

        setBusy(button, true);

        try {
            const result = await post(
                "/api/email/verify",
                { code }
            );

            state.email = {
                email:
                    result.email ||
                    emailPendingAddress,

                verified: bool(
                    result.verified,
                    true
                )
            };

            emailPendingAddress = "";
            emailResendDeadline = 0;

            setValue("bindingPassword", "");
            setValue("bindingCode", "");

            renderEmailState();

            hide("emailBindingForm");
            hide("emailCodeForm");

            closeDialog("emailDialog");

            toast(
                "Электронная почта успешно подтверждена!",
                "success"
            );

            emit("email:verified", {
                email: state.email.email
            });
        } catch (error) {
            reportError(error);

            setValue("bindingCode", "");

            focusInput("bindingCode");
        } finally {
            setBusy(button, false);
        }
    }

    function initEmail() {
        listen(
            "emailBindingForm",
            "submit",
            handleEmailBinding
        );

        listen(
            "emailCodeForm",
            "submit",
            verifyBoundEmail
        );

        listen("emailDialog", "close", () => {
            setValue("bindingPassword", "");
            setValue("bindingCode", "");
        });
    }

    Object.assign(ZERO, {
        loadEmail,
        renderEmailState,
        openEmailSettings
    });

    // =========================================================
    // 28. ANIMATION ENGINE
    // =========================================================

    const animationDefinitions = [
        {
            key: "chat_selection",
            title: "Выбор чата",
            description:
                "Плавное выделение диалогов"
        },
        {
            key: "screen_transitions",
            title: "Переходы между экранами",
            description:
                "Открытие и закрытие разделов"
        },
        {
            key: "tab_transitions",
            title: "Переключение вкладок",
            description:
                "Анимации разделов и фильтров"
        },
        {
            key: "message_appearance",
            title: "Появление сообщений",
            description:
                "Плавное появление новых сообщений"
        },
        {
            key: "message_delete",
            title: "Удаление сообщений",
            description:
                "Исчезновение удаляемых сообщений"
        },
        {
            key: "windows",
            title: "Всплывающие окна",
            description:
                "Профили, настройки и меню"
        },
        {
            key: "button_effects",
            title: "Эффекты кнопок",
            description:
                "Наведение и нажатия"
        },
        {
            key: "branding",
            title: "Анимация ZERO",
            description:
                "Логотип и фирменные эффекты"
        },
        {
            key: "unread",
            title: "Непрочитанные сообщения",
            description:
                "Анимация счётчиков уведомлений"
        },
        {
            key: "loading",
            title: "Индикаторы загрузки",
            description:
                "Загрузчики и ожидание данных"
        },
        {
            key: "recording",
            title: "Запись сообщений",
            description:
                "Голосовые сообщения и видеокружки"
        },
        {
            key: "media_playback",
            title: "Воспроизведение медиа",
            description:
                "Эффекты аудио, видео и галереи"
        }
    ];

    let themeAnimationsEnabled = true;

    const reducedMotion = window.matchMedia(
        "(prefers-reduced-motion: reduce)"
    );

    function animationEnabled(key) {
        if (reducedMotion.matches) {
            return false;
        }

        if (!themeAnimationsEnabled) {
            return false;
        }

        if (!bool(state.profile?.animations_enabled, true)) {
            return false;
        }

        return state.animations[key] !== false;
    }

    function installAnimationRules() {
        if ($("zeroAnimationRules")) {
            return;
        }

        const style = create("style");

        style.id = "zeroAnimationRules";

        const groups = {
            chat_selection: [
                ".chat-item"
            ],

            screen_transitions: [
                ".app-shell",
                "#conversation",
                "#welcomeScreen",
                "#sidebar",
                "#chatArea",
                ".auth-panel"
            ],

            tab_transitions: [
                ".rail-button",
                "#chatFilters button",
                "#mobileNavigation button",
                ".gallery-tabs button"
            ],

            message_appearance: [
                ".message.new-message"
            ],

            message_delete: [
                ".message.deleting"
            ],

            windows: [
                "dialog",
                ".modal",
                ".popup-menu",
                ".toast"
            ],

            button_effects: [
                "button",
                ".button",
                ".icon-button"
            ],

            branding: [
                "#splashScreen",
                ".splash-logo",
                ".brand-logo",
                ".zero-logo"
            ],

            unread: [
                ".unread-badge",
                "#totalUnread",
                "#newMessagesCount"
            ],

            loading: [
                ".spinner",
                ".loader",
                "#historyLoader",
                "#globalLoader",
                "#sidebarLoading"
            ],

            recording: [
                "#recordingBar",
                "#recordingWaveform",
                ".circle-recording-ring"
            ],

            media_playback: [
                ".voice-message",
                ".circle-message",
                "#mediaViewer",
                ".gallery-item"
            ]
        };

        const rules = [];

        for (const [key, selectors] of Object.entries(groups)) {
            const prefix = `body.no-anim-${key}`;

            const scoped = [];

            for (const selector of selectors) {
                scoped.push(
                    `${prefix} ${selector}`,
                    `${prefix} ${selector}::before`,
                    `${prefix} ${selector}::after`
                );
            }

            rules.push(`
                ${scoped.join(",\n")} {
                    animation: none !important;
                    transition: none !important;
                }
            `);
        }

        rules.push(`
            body.animations-disabled *,
            body.animations-disabled *::before,
            body.animations-disabled *::after {
                animation-duration: 0.001ms !important;
                animation-iteration-count: 1 !important;
                transition-duration: 0.001ms !important;
                scroll-behavior: auto !important;
            }

            .animation-option-copy {
                display: flex;
                flex-direction: column;
                gap: 4px;
                flex: 1;
                min-width: 0;
            }

            .animation-option-description {
                font-size: 12px;
                opacity: .65;
                line-height: 1.4;
            }

            .animation-option-title {
                font-size: 14px;
                font-weight: 500;
            }

            .settings-row.animation-inactive {
                opacity: .5;
            }
        `);

        style.textContent = rules.join("\n");

        document.head.appendChild(style);
    }

    function applyAnimations() {
        const config = safeJSON(
            state.profile?.animations_config,
            {}
        );

        state.animations = {};

        for (const item of animationDefinitions) {
            state.animations[item.key] = bool(
                config?.[item.key],
                true
            );
        }

        const enabled =
            bool(state.profile?.animations_enabled, true) &&
            themeAnimationsEnabled &&
            !reducedMotion.matches;

        document.body.classList.toggle(
            "animations-disabled",
            !enabled
        );

        for (const item of animationDefinitions) {
            document.body.classList.toggle(
                `no-anim-${item.key}`,
                !animationEnabled(item.key)
            );
        }

        emit("animations:updated", {
            enabled,
            config: {
                ...state.animations
            }
        });
    }

    function setThemeAnimations(enabled) {
        themeAnimationsEnabled = enabled !== false;

        applyAnimations();
    }

    function updateAnimationControls() {
        const enabled = checked("animationsEnabled");

        $$(
            "#animationOptions input[type='checkbox']"
        ).forEach((input) => {
            input.disabled = !enabled;

            input.closest(".settings-row")
                ?.classList.toggle(
                    "animation-inactive",
                    !enabled
                );
        });
    }

    function openAnimationSettings() {
        const container = $("animationOptions");

        if (!container) {
            return;
        }

        clear(container);

        setChecked(
            "animationsEnabled",
            bool(state.profile?.animations_enabled, true)
        );

        for (const item of animationDefinitions) {
            const row = create(
                "label",
                "settings-row"
            );

            const copy = create(
                "div",
                "animation-option-copy"
            );

            const title = create(
                "span",
                "animation-option-title",
                item.title
            );

            const description = create(
                "span",
                "animation-option-description",
                item.description
            );

            const input = create(
                "input",
                "switch"
            );

            input.type = "checkbox";

            input.id = `animation_${item.key}`;

            input.dataset.animation = item.key;

            input.checked =
                state.animations[item.key] !== false;

            copy.append(
                title,
                description
            );

            row.append(
                copy,
                input
            );

            container.appendChild(row);
        }

        updateAnimationControls();

        openDialog("animationsDialog");
    }

    async function saveAnimations(event) {
        event.preventDefault();

        const button = submitButton(
            event.currentTarget
        );

        if (button?.dataset.busy === "1") {
            return;
        }

        const config = {};

        for (const item of animationDefinitions) {
            config[item.key] = checked(
                `animation_${item.key}`
            );
        }

        setBusy(button, true);

        try {
            await updateMe({
                animations_enabled:
                    checked("animationsEnabled"),

                animations_config: config
            });

            closeDialog("animationsDialog");

            toast(
                "Настройки анимаций сохранены.",
                "success"
            );
        } catch (error) {
            reportError(error);
        } finally {
            setBusy(button, false);
        }
    }

    function initAnimations() {
        installAnimationRules();

        listen(
            "animationsEnabled",
            "change",
            updateAnimationControls
        );

        listen(
            "animationsForm",
            "submit",
            saveAnimations
        );

        if (reducedMotion.addEventListener) {
            reducedMotion.addEventListener(
                "change",
                applyAnimations
            );
        }

        const settings = $("settingsDialog");

        if (
            settings &&
            !settings.querySelector(
                '[data-action="animations"]'
            )
        ) {
            const privacyButton = settings.querySelector(
                '[data-action="privacy"]'
            );

            if (privacyButton?.parentElement) {
                const button = create(
                    "button",
                    "settings-row",
                    "Анимации"
                );

                button.type = "button";

                button.dataset.action = "animations";

                privacyButton.after(button);
            }
        }
    }

    Object.assign(ZERO, {
        animationEnabled,
        animationDefinitions,
        applyAnimations,
        setThemeAnimations,
        openAnimationSettings
    });

    // =========================================================
    // 29. BLOCKED USERS
    // =========================================================

    async function changeBlock(
        peerId,
        shouldBlock,
        name = "Пользователь"
    ) {
        const id = Number(peerId);

        if (
            !Number.isInteger(id) ||
            id <= 0 ||
            id === Number(state.me?.id)
        ) {
            return;
        }

        const accepted = await confirmAction(
            shouldBlock
                ? "Заблокировать пользователя?"
                : "Разблокировать пользователя?",

            shouldBlock
                ? `${name} больше не сможет отправлять вам сообщения.`
                : `${name} снова сможет отправлять вам сообщения, если нет других ограничений.`,

            shouldBlock
                ? "Заблокировать"
                : "Разблокировать",

            shouldBlock
        );

        if (!accepted) {
            return;
        }

        if (shouldBlock) {
            await post(
                `/api/block/${id}`,
                {}
            );
        } else {
            await del(
                `/api/block/${id}`
            );
        }

        if (
            Number(state.activeProfile?.id) === id
        ) {
            state.activeProfile.blocked_by_me =
                shouldBlock;

            renderProfileWindow(
                state.activeProfile
            );
        }

        const chat = findChat(id);

        if (chat) {
            chat.blocked_by_me = shouldBlock;
        }

        emit("block:updated", {
            peerId: id,
            blocked: shouldBlock
        });

        toast(
            shouldBlock
                ? "Пользователь заблокирован."
                : "Пользователь разблокирован.",
            "success"
        );

        if ($("blockedDialog")?.open) {
            await loadBlockedUsers();
        }

        await ZERO.chat?.refresh?.();
    }

    async function loadBlockedUsers() {
        const result = await get(
            "/api/blocks"
        );

        const users = Array.isArray(result.users)
            ? result.users
            : [];

        const container = $("blockedUsersList");

        if (!container) {
            return;
        }

        clear(container);

        visible(
            "blockedUsersEmpty",
            users.length === 0
        );

        for (const user of users) {
            const card = create(
                "div",
                "blocked-user list-card"
            );

            const avatar = create(
                "div",
                "avatar"
            );

            avatar.style.width = "44px";
            avatar.style.height = "44px";

            renderAvatar(
                avatar,
                user,
                { ring: false }
            );

            const content = create(
                "div",
                "list-card-content"
            );

            const title = create(
                "div",
                "list-card-title",
                displayName(user, false)
            );

            const description = create(
                "div",
                "list-card-text",
                user.username
                    ? `@${user.username}`
                    : ""
            );

            content.append(
                title,
                description
            );

            const button = create(
                "button",
                "secondary-button",
                "Разблокировать"
            );

            button.type = "button";

            button.addEventListener(
                "click",
                async () => {
                    if (button.disabled) {
                        return;
                    }

                    setBusy(button, true);

                    try {
                        await changeBlock(
                            user.id,
                            false,
                            displayName(user)
                        );
                    } catch (error) {
                        reportError(error);
                    } finally {
                        setBusy(button, false);
                    }
                }
            );

            card.append(
                avatar,
                content,
                button
            );

            container.appendChild(card);
        }
    }

    async function openBlockedUsers() {
        globalLoading(true);

        try {
            await loadBlockedUsers();

            openDialog("blockedDialog");
        } finally {
            globalLoading(false);
        }
    }

    Object.assign(ZERO, {
        changeBlock,
        loadBlockedUsers,
        openBlockedUsers
    });

    // =========================================================
    // 30. PRESENCE AND ONLINE STATUS
    // =========================================================

    let presenceInProgress = false;

    let lastPresenceAt = 0;

    async function updatePresence(force = false) {
        if (
            !state.authenticated ||
            !state.token ||
            !navigator.onLine ||
            document.hidden ||
            presenceInProgress
        ) {
            return;
        }

        const now = Date.now();

        if (
            !force &&
            now - lastPresenceAt < 20000
        ) {
            return;
        }

        presenceInProgress = true;

        try {
            await post(
                "/api/presence",
                {},
                {
                    timeout: 12000
                }
            );

            lastPresenceAt = Date.now();

            setConnection(true);
        } catch (error) {
            if (
                error.name !== "AbortError" &&
                error.status !== 401 &&
                error.status !== 429
            ) {
                if (error.status === 0) {
                    setConnection(false);
                }
            }
        } finally {
            presenceInProgress = false;
        }
    }

    function startPresence() {
        stopPresence();

        updatePresence(true);

        state.presenceTimer = setInterval(
            () => {
                updatePresence();
            },
            25000
        );
    }

    function stopPresence() {
        clearInterval(state.presenceTimer);

        state.presenceTimer = null;

        lastPresenceAt = 0;
    }

    Object.assign(ZERO, {
        startPresence,
        stopPresence,
        updatePresence
    });

    // =========================================================
    // 31. NOTIFICATION SOUNDS
    // =========================================================

    let audioContext = null;

    let lastNotificationSound = 0;

    function getAudioContext() {
        if (audioContext?.state === "closed") {
            audioContext = null;
        }

        if (audioContext) {
            return audioContext;
        }

        const Context =
            window.AudioContext ||
            window.webkitAudioContext;

        if (!Context) {
            return null;
        }

        try {
            audioContext = new Context();

            return audioContext;
        } catch {
            return null;
        }
    }

    async function unlockAudio() {
        const context = getAudioContext();

        if (!context) {
            return;
        }

        if (context.state === "suspended") {
            try {
                await context.resume();
            } catch {
                // A user gesture may still be required.
            }
        }
    }

    async function playNotificationSound(
        force = false
    ) {
        if (
            !force &&
            state.preferences.notificationSound === false
        ) {
            return;
        }

        if (
            !force &&
            Date.now() - lastNotificationSound < 1000
        ) {
            return;
        }

        const context = getAudioContext();

        if (!context) {
            return;
        }

        try {
            if (context.state === "suspended") {
                await context.resume();
            }

            if (context.state !== "running") {
                return;
            }

            lastNotificationSound = Date.now();

            const now = context.currentTime;

            const master = context.createGain();

            master.gain.setValueAtTime(
                0.0001,
                now
            );

            master.gain.exponentialRampToValueAtTime(
                0.12,
                now + 0.025
            );

            master.gain.exponentialRampToValueAtTime(
                0.0001,
                now + 0.52
            );

            master.connect(context.destination);

            const frequencies = [
                {
                    frequency: 659.25,
                    delay: 0
                },
                {
                    frequency: 987.77,
                    delay: 0.095
                }
            ];

            for (const note of frequencies) {
                const oscillator =
                    context.createOscillator();

                const gain =
                    context.createGain();

                oscillator.type = "sine";

                oscillator.frequency.setValueAtTime(
                    note.frequency,
                    now + note.delay
                );

                gain.gain.setValueAtTime(
                    0.001,
                    now + note.delay
                );

                gain.gain.linearRampToValueAtTime(
                    0.7,
                    now + note.delay + 0.02
                );

                gain.gain.exponentialRampToValueAtTime(
                    0.001,
                    now + note.delay + 0.34
                );

                oscillator.connect(gain);

                gain.connect(master);

                oscillator.start(
                    now + note.delay
                );

                oscillator.stop(
                    now + note.delay + 0.36
                );
            }

            setTimeout(() => {
                try {
                    master.disconnect();
                } catch {
                    // Already disconnected.
                }
            }, 800);
        } catch {
            // Some browsers restrict automatic sound.
        }
    }

    Object.assign(ZERO, {
        unlockAudio,
        playNotificationSound
    });

    // =========================================================
    // 32. BROWSER NOTIFICATIONS
    // =========================================================

    let notificationLoopGeneration = 0;

    const activeBrowserNotifications = new Set();

    function browserNotificationsSupported() {
        return (
            "Notification" in window &&
            window.isSecureContext
        );
    }

    async function configureBrowserNotifications(
        enabled
    ) {
        const checkbox = $("browserNotifications");

        if (!enabled) {
            state.preferences.browserNotifications = false;

            savePreferences();

            for (const notification of
                activeBrowserNotifications) {
                notification.close();
            }

            activeBrowserNotifications.clear();

            return;
        }

        if (!browserNotificationsSupported()) {
            if (checkbox) {
                checkbox.checked = false;
            }

            state.preferences.browserNotifications = false;

            savePreferences();

            toast(
                "Этот браузер не поддерживает такие уведомления или сайт открыт без HTTPS.",
                "error",
                5000
            );

            return;
        }

        try {
            let permission = Notification.permission;

            if (permission === "default") {
                permission =
                    await Notification.requestPermission();
            }

            const granted = permission === "granted";

            state.preferences.browserNotifications =
                granted;

            if (checkbox) {
                checkbox.checked = granted;
            }

            savePreferences();

            if (granted) {
                toast(
                    "Уведомления браузера включены.",
                    "success"
                );
            } else {
                toast(
                    "Разрешите уведомления в настройках браузера.",
                    "info",
                    5000
                );
            }
        } catch {
            state.preferences.browserNotifications = false;

            if (checkbox) {
                checkbox.checked = false;
            }

            savePreferences();

            toast(
                "Не удалось включить уведомления.",
                "error"
            );
        }
    }

    function notificationPreview(item) {
        const previewsAllowed = bool(
            state.privacy?.notification_preview,
            false
        );

        if (!previewsAllowed) {
            return {
                title: "ZERO",
                body: "Новое сообщение"
            };
        }

        let body = String(item.body || "").trim();

        if (!body) {
            const labels = {
                image: "Фотография",
                video: "Видеозапись",
                voice: "Голосовое сообщение",
                circle: "Видеокружок",
                audio: "Аудиозапись",
                file: "Документ"
            };

            body =
                labels[item.kind] ||
                "Новое сообщение";
        }

        return {
            title:
                item.alias ||
                item.display_name ||
                item.username ||
                "ZERO",

            body: truncate(body, 160)
        };
    }

    function showBrowserNotification(item) {
        if (
            !state.preferences.browserNotifications ||
            !browserNotificationsSupported() ||
            Notification.permission !== "granted"
        ) {
            return;
        }

        const preview = notificationPreview(item);

        const generation = state.sessionGeneration;

        try {
            const notification = new Notification(
                preview.title,
                {
                    body: preview.body,

                    tag: `zero-message-${item.sender_id}`,

                    silent: true,

                    timestamp: Date.now()
                }
            );

            activeBrowserNotifications.add(
                notification
            );

            notification.onclick = () => {
                notification.close();

                if (
                    generation !== state.sessionGeneration ||
                    !state.authenticated
                ) {
                    return;
                }

                window.focus();

                closeAllDialogs();

                Promise.resolve(
                    openChat(
                        Number(item.sender_id)
                    )
                ).catch(reportError);
            };

            notification.onclose = () => {
                activeBrowserNotifications.delete(
                    notification
                );
            };

            setTimeout(() => {
                notification.close();

                activeBrowserNotifications.delete(
                    notification
                );
            }, 12000);
        } catch {
            // Mobile browsers may require a Service Worker.
        }
    }

    function handleIncomingNotification(item) {
        if (!item?.sender_id) {
            return;
        }

        const peerId = Number(item.sender_id);

        if (peerId === Number(state.me?.id)) {
            return;
        }

        const chat = findChat(peerId);

        if (
            bool(chat?.muted) ||
            bool(chat?.blocked_by_me)
        ) {
            return;
        }

        const activePeer =
            typeof state.activePeer === "object"
                ? state.activePeer?.id
                : state.activePeer;

        const lookingAtConversation =
            Number(activePeer) === peerId &&
            !document.hidden &&
            document.hasFocus() &&
            !$("conversation")?.hidden &&
            (
                !isMobile() ||
                $("appScreen")?.classList.contains(
                    "chat-open"
                )
            );

        if (lookingAtConversation) {
            return;
        }

        playNotificationSound();

        if (
            document.hidden ||
            !document.hasFocus()
        ) {
            showBrowserNotification(item);
        } else {
            const preview = notificationPreview(item);

            toast(
                `${preview.title}: ${preview.body}`,
                "info",
                4500
            );
        }

        emit("notification", {
            notification: item
        });
    }

    async function pollNotifications(
        loopGeneration
    ) {
        if (
            loopGeneration !== notificationLoopGeneration ||
            !state.authenticated ||
            !state.token
        ) {
            return;
        }

        let nextDelay = document.hidden
            ? 12000
            : 5000;

        try {
            if (!navigator.onLine) {
                nextDelay = 10000;
                return;
            }

            const path = query(
                "/api/notifications",
                {
                    after:
                        state.notificationCursor
                }
            );

            const result = await get(
                path,
                {
                    timeout: 16000
                }
            );

            if (
                loopGeneration !==
                    notificationLoopGeneration ||
                !state.authenticated
            ) {
                return;
            }

            const firstRequest =
                state.notificationCursor === null;

            if (
                result.cursor !== undefined &&
                result.cursor !== null
            ) {
                state.notificationCursor =
                    result.cursor;
            }

            const items = Array.isArray(
                result.notifications
            )
                ? result.notifications
                : [];

            if (!firstRequest) {
                for (const item of items) {
                    handleIncomingNotification(
                        item
                    );
                }
            }

            if (items.length > 0) {
                emit("notifications:received", {
                    notifications: items
                });
            }

            if (result.has_more) {
                nextDelay = 500;
            }
        } catch (error) {
            if (error.status === 429) {
                nextDelay = Math.max(
                    10000,
                    Number(
                        error.data?.retry_after || 15
                    ) * 1000
                );
            } else {
                nextDelay = 12000;
            }
        } finally {
            if (
                loopGeneration ===
                    notificationLoopGeneration &&
                state.authenticated
            ) {
                state.notificationTimer =
                    setTimeout(() => {
                        pollNotifications(
                            loopGeneration
                        );
                    }, nextDelay);
            }
        }
    }

    function startNotifications() {
        stopNotifications();

        state.notificationCursor = null;

        const generation =
            ++notificationLoopGeneration;

        pollNotifications(generation);
    }

    function stopNotifications() {
        notificationLoopGeneration += 1;

        clearTimeout(
            state.notificationTimer
        );

        state.notificationTimer = null;

        for (const notification of
            activeBrowserNotifications) {
            notification.close();
        }

        activeBrowserNotifications.clear();
    }

    function initNotifications() {
        listen(
            "browserNotifications",
            "change",
            (event) => {
                configureBrowserNotifications(
                    event.target.checked
                ).catch(reportError);
            }
        );

        listen(
            "notificationSound",
            "change",
            (event) => {
                const enabled =
                    event.target.checked;

                state.preferences.notificationSound =
                    enabled;

                savePreferences();

                if (enabled) {
                    unlockAudio()
                        .then(() => {
                            playNotificationSound(true);
                        });
                }
            }
        );

        document.addEventListener(
            "pointerdown",
            unlockAudio,
            {
                once: true,
                passive: true
            }
        );

        document.addEventListener(
            "keydown",
            unlockAudio,
            { once: true }
        );
    }

    Object.assign(ZERO, {
        startNotifications,
        stopNotifications,
        notificationPreview,
        configureBrowserNotifications
    });

    // =========================================================
    // 33. CLIPBOARD
    // =========================================================

    async function copyText(source) {
        const content = String(source ?? "");

        if (!content) {
            return false;
        }

        try {
            if (
                navigator.clipboard &&
                window.isSecureContext
            ) {
                await navigator.clipboard.writeText(
                    content
                );

                toast(
                    "Скопировано.",
                    "success",
                    1800
                );

                return true;
            }
        } catch {
            // Try the compatibility fallback below.
        }

        const textarea = create("textarea");

        textarea.value = content;

        textarea.setAttribute(
            "readonly",
            ""
        );

        textarea.style.position = "fixed";
        textarea.style.left = "-9999px";
        textarea.style.top = "0";

        const root =
            Array.from(
                document.querySelectorAll(
                    "dialog[open]"
                )
            ).pop() || document.body;

        root.appendChild(textarea);

        textarea.focus();
        textarea.select();

        try {
            const copied = document.execCommand(
                "copy"
            );

            if (copied) {
                toast(
                    "Скопировано.",
                    "success",
                    1800
                );

                return true;
            }
        } catch {
            // Clipboard access is unavailable.
        } finally {
            textarea.remove();
        }

        toast(
            "Не удалось скопировать текст.",
            "error"
        );

        return false;
    }

    ZERO.copyText = copyText;

    // =========================================================
    // 34. MOBILE VIEWPORT
    // =========================================================

    function updateViewport() {
        const viewport = window.visualViewport;

        const height = viewport?.height ||
            window.innerHeight;

        const width = viewport?.width ||
            window.innerWidth;

        const root = document.documentElement;

        root.style.setProperty(
            "--app-height",
            `${Math.round(height)}px`
        );

        root.style.setProperty(
            "--app-width",
            `${Math.round(width)}px`
        );

        root.style.setProperty(
            "--vh",
            `${height * 0.01}px`
        );

        const keyboardOpen =
            window.innerHeight - height > 150;

        document.body.classList.toggle(
            "keyboard-open",
            keyboardOpen
        );

        document.body.classList.toggle(
            "mobile-layout",
            isMobile()
        );

        emit("viewport:change", {
            width,
            height,
            keyboardOpen,
            mobile: isMobile()
        });
    }

    function initViewport() {
        const update = debounce(
            updateViewport,
            45
        );

        window.addEventListener(
            "resize",
            update
        );

        window.addEventListener(
            "orientationchange",
            () => {
                setTimeout(
                    updateViewport,
                    200
                );
            }
        );

        if (window.visualViewport) {
            window.visualViewport.addEventListener(
                "resize",
                update
            );

            window.visualViewport.addEventListener(
                "scroll",
                update
            );
        }

        updateViewport();
    }

    ZERO.updateViewport = updateViewport;

    // =========================================================
    // 35. GLOBAL CONNECTION EVENTS
    // =========================================================

    let reconnectInProgress = false;

    async function reconnect() {
        if (
            reconnectInProgress ||
            !navigator.onLine
        ) {
            return;
        }

        reconnectInProgress = true;

        try {
            await get(
                "/api/health",
                {
                    auth: false,
                    timeout: 10000
                }
            );

            setConnection(true);

            if (
                state.token &&
                !state.authenticated &&
                !state.resetToken &&
                currentAuthPanel === "login"
            ) {
                await restoreSession();

                return;
            }

            if (!state.authenticated) {
                return;
            }

            await updatePresence(true);

            emit("connection:restored", {});

            await ZERO.chat?.refresh?.();
        } catch (error) {
            if (
                error.status === 0 ||
                !navigator.onLine
            ) {
                setConnection(false);
            }
        } finally {
            reconnectInProgress = false;
        }
    }

    function initConnectionEvents() {
        window.addEventListener(
            "offline",
            () => {
                setConnection(false);

                emit("connection:lost", {});
            }
        );

        window.addEventListener(
            "online",
            () => {
                reconnect();
            }
        );

        document.addEventListener(
            "visibilitychange",
            () => {
                if (!state.authenticated) {
                    return;
                }

                if (document.hidden) {
                    emit("app:hidden", {});

                    ZERO.chat?.stopTyping?.()
                        ?.catch?.(() => {});

                    return;
                }

                updatePresence(true);

                emit("app:visible", {});

                if (!state.connected) {
                    reconnect();
                }
            }
        );

        window.addEventListener(
            "pageshow",
            (event) => {
                if (
                    event.persisted &&
                    state.authenticated
                ) {
                    reconnect();
                }
            }
        );

        window.addEventListener(
            "focus",
            () => {
                if (state.authenticated) {
                    emit("app:focus", {});

                    updatePresence();
                }
            }
        );

        window.addEventListener(
            "blur",
            () => {
                emit("app:blur", {});
            }
        );

        listen(
            "offlineBanner",
            "click",
            reconnect
        );

        setConnection(navigator.onLine);
    }

    ZERO.reconnect = reconnect;

    // =========================================================
    // 36. MULTIPLE TABS AND SESSION CLEANUP
    // =========================================================

    function clearPrivateInterface() {
        profileRequestNumber += 1;
        editGeneration += 1;

        editAvatarData = "";
        editCoverData = "";

        emailPendingAddress = "";
        emailResendDeadline = 0;

        avatarProcessing = false;
        coverProcessing = false;

        themeAnimationsEnabled = true;

        [
            "editDisplayName",
            "editStatus",
            "editBio",
            "editOnlineText",
            "editOfflineText",
            "bindingEmail",
            "bindingPassword",
            "bindingCode",
            "forgotEmail",
            "messageSearchInput"
        ].forEach((id) => {
            setValue(id, "");
        });

        [
            "editAvatarPreview",
            "editCoverPreview",
            "profileCover",
            "viewerContent",
            "galleryGrid",
            "messageInfoContent",
            "attachmentPreviewContent",
            "toastContainer"
        ].forEach((id) => {
            const element = $(id);

            if (!element) {
                return;
            }

            if (
                id !== "profileCover" &&
                id !== "editCoverPreview"
            ) {
                clear(element);
            }

            element.style.backgroundImage = "";
            element.style.boxShadow = "";
        });

        text("settingsEmailState", "");
        text("emailCurrent", "");
        text("verifyEmail", "");

        for (const item of animationDefinitions) {
            document.body.classList.remove(
                `no-anim-${item.key}`
            );
        }

        for (const module of [
            ZERO.chat,
            ZERO.media,
            ZERO.themes
        ]) {
            try {
                const result = module?.stop?.();

                if (result?.catch) {
                    result.catch(() => {});
                }
            } catch {
                // Continue clearing the remaining modules.
            }
        }
    }

    function initSessionSynchronization() {
        on(
            "session:clear",
            clearPrivateInterface
        );

        window.addEventListener(
            "storage",
            (event) => {
                if (
                    event.key !== TOKEN_KEY &&
                    event.key !== null
                ) {
                    return;
                }

                const stored = storage.get(
                    TOKEN_KEY
                );

                if (stored === state.token) {
                    return;
                }

                /*
                 * Another tab changed the account.
                 * Reload instead of clearing its new token.
                 */

                state.sessionGeneration += 1;

                abortAllRequests();

                stopPresence();
                stopNotifications();

                clearPrivateInterface();

                hide("appScreen");

                window.location.reload();
            }
        );

        window.addEventListener(
            "hashchange",
            () => {
                const token = parseRecoveryLink();

                if (!token) {
                    return;
                }

                if (state.authenticated) {
                    clearLocalSession();
                }

                state.resetToken = token;

                showAuthentication("reset");
            }
        );
    }

    // =========================================================
    // 37. TOASTS INSIDE NATIVE DIALOGS
    // =========================================================

    function initDialogToasts() {
        const container = $("toastContainer");

        if (!container) {
            return;
        }

        const originalParent =
            container.parentElement || document.body;

        const openDialogs = [];

        function updateToastLocation() {
            for (let i = openDialogs.length - 1; i >= 0; i--) {
                const dialog = openDialogs[i];

                if (!dialog.open) {
                    openDialogs.splice(i, 1);
                }
            }

            const target =
                openDialogs[openDialogs.length - 1] ||
                originalParent;

            if (container.parentElement !== target) {
                target.appendChild(container);
            }
        }

        on("dialog:open", ({ id }) => {
            const dialog = $(id);

            if (!dialog) {
                return;
            }

            const previousIndex =
                openDialogs.indexOf(dialog);

            if (previousIndex >= 0) {
                openDialogs.splice(previousIndex, 1);
            }

            openDialogs.push(dialog);

            updateToastLocation();
        });

        on("dialog:close", () => {
            updateToastLocation();
        });
    }

    // =========================================================
    // 38. KEYBOARD SHORTCUTS
    // =========================================================

    function initKeyboardShortcuts() {
        document.addEventListener(
            "keydown",
            (event) => {
                if (!state.authenticated) {
                    return;
                }

                if (
                    event.defaultPrevented ||
                    event.isComposing
                ) {
                    return;
                }

                if (
                    document.querySelector(
                        "dialog[open]"
                    )
                ) {
                    return;
                }

                const modifier =
                    event.ctrlKey || event.metaKey;

                if (
                    modifier &&
                    event.key.toLowerCase() === "k"
                ) {
                    event.preventDefault();

                    if (isMobile()) {
                        mobileBack();
                    }

                    focusInput("globalSearch");

                    $("globalSearch")?.select();

                    return;
                }

                if (
                    modifier &&
                    event.key === ","
                ) {
                    event.preventDefault();

                    openSettings();

                    return;
                }

                if (
                    event.key === "Escape" &&
                    document.activeElement ===
                        $("globalSearch")
                ) {
                    setValue("globalSearch", "");

                    $("globalSearch")?.dispatchEvent(
                        new Event("input", {
                            bubbles: true
                        })
                    );

                    $("globalSearch")?.blur();
                }
            }
        );
    }

    // =========================================================
    // 39. SPLASH SCREEN
    // =========================================================

    const splashStartedAt = performance.now();

    let splashClosed = false;

    function splashStatus(message) {
        text(
            "splashStatus",
            message
        );
    }

    async function finishSplash() {
        if (splashClosed) {
            return;
        }

        splashClosed = true;

        const splash = $("splashScreen");

        if (!splash) {
            return;
        }

        const elapsed =
            performance.now() - splashStartedAt;

        const minimumDuration =
            reducedMotion.matches
                ? 0
                : 850;

        if (elapsed < minimumDuration) {
            await sleep(
                minimumDuration - elapsed
            );
        }

        splashStatus("Готово");

        if (
            !reducedMotion.matches &&
            animationEnabled("branding")
        ) {
            splash.classList.add("leaving");

            await sleep(420);
        }

        hide(splash);

        document.body.classList.add(
            "zero-loaded"
        );

        emit("splash:closed", {});
    }

    Object.assign(ZERO, {
        splashStatus,
        finishSplash
    });

    // =========================================================
    // 40. MODULE INITIALIZATION
    // =========================================================

    async function initializeModules() {
        const modules = [
            {
                name: "chat",
                module: ZERO.chat
            },
            {
                name: "media",
                module: ZERO.media
            },
            {
                name: "themes",
                module: ZERO.themes
            }
        ];

        for (const item of modules) {
            if (!item.module) {
                console.info(
                    `ZERO: модуль ${item.name} пока не подключён.`
                );

                continue;
            }

            if (
                typeof item.module.init !== "function"
            ) {
                continue;
            }

            try {
                await item.module.init();
            } catch (error) {
                console.error(
                    `ZERO: ошибка инициализации ${item.name}.`,
                    error
                );

                toast(
                    `Не удалось инициализировать модуль ${item.name}.`,
                    "error",
                    6000
                );
            }
        }
    }

    // =========================================================
    // 41. APPLICATION INITIALIZATION
    // =========================================================

    async function initialize() {
        if (state.initialized) {
            return;
        }

        state.initialized = true;

        const recoveryToken = parseRecoveryLink();

        try {
            splashStatus(
                "Подготовка интерфейса…"
            );

            initViewport();

            initDialogs();
            initConfirmDialogs();

            initDialogToasts();

            initPopupMenus();

            initAuthentication();
            initNavigation();

            initProfileWindow();
            initProfileEditor();

            initPrivacy();
            initEmail();

            initAnimations();

            initNotifications();

            initConnectionEvents();

            initSessionSynchronization();

            initKeyboardShortcuts();

            splashStatus(
                "Загрузка модулей…"
            );

            await initializeModules();

            if (recoveryToken) {
                state.resetToken = recoveryToken;

                showAuthentication("reset");

                splashStatus(
                    "Восстановление доступа…"
                );

                return;
            }

            if (state.token) {
                splashStatus(
                    "Проверка аккаунта…"
                );

                const restored = await restoreSession();

                if (restored) {
                    splashStatus(
                        "Загрузка ваших чатов…"
                    );
                }
            } else {
                splashStatus(
                    "Добро пожаловать в ZERO"
                );

                showAuthentication("login");
            }

            emit("app:ready", {
                version: VERSION,
                codename: CODENAME,
                authenticated: state.authenticated
            });
        } catch (error) {
            console.error(
                "ZERO: ошибка запуска интерфейса.",
                error
            );

            if (!state.authenticated) {
                showAuthentication("login");

                authError(
                    "Не удалось полностью загрузить ZERO. Обновите страницу."
                );
            } else {
                showApplication();

                toast(
                    "Некоторые функции не удалось загрузить. Обновите страницу.",
                    "error",
                    6000
                );
            }
        } finally {
            await finishSplash();
        }
    }

    ZERO.initialize = initialize;

    // =========================================================
    // 42. BOOT
    // =========================================================

    if (document.readyState === "loading") {
        document.addEventListener(
            "DOMContentLoaded",
            initialize,
            { once: true }
        );
    } else {
        setTimeout(
            initialize,
            0
        );
    }

})();
