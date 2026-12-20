/*
 * ZERO Messenger
 * Version 0.20 — Aurora
 *
 * Chat engine
 * Conversations
 * User search
 * Archive
 * Chat navigation
 * Message synchronization
 */

(() => {
    "use strict";

    // =========================================================
    // 01. APPLICATION DEPENDENCIES
    // =========================================================

    const Z = window.ZERO;

    if (!Z) {
        console.error(
            "ZERO Chat: основной модуль не найден."
        );

        return;
    }

    const {
        $,
        $$,
        state,

        show,
        hide,
        visible,
        text,
        clear,
        create,
        listen,
        value,
        setValue,
        focusInput,

        get,
        post,
        put,
        patch,
        del,
        query,

        toast,
        reportError,
        getErrorMessage,

        displayName,
        renderAvatar,
        renderPresence,

        chatTime,
        formatTime,
        formatDate,
        dayKey,
        dayLabel,

        cloneTemplate,
        debounce,
        truncate,
        clientId,
        bool,
        clamp,
        sleep,

        emit,
        on,

        openDialog,
        closeDialog,
        closeMenus,
        positionPopup,
        togglePopup,

        animationEnabled,
        isMobile
    } = Z;

    const Chat = Z.chat = {};

    // =========================================================
    // 02. CONFIGURATION
    // =========================================================

    const CONFIG = Object.freeze({
        MESSAGE_LIMIT: 60,

        MAX_MESSAGE_LENGTH: 2000,

        CHAT_REFRESH_INTERVAL: 9000,

        CHAT_BACKGROUND_INTERVAL: 25000,

        EVENT_INTERVAL: 2300,

        EVENT_BACKGROUND_INTERVAL: 10000,

        TYPING_INTERVAL: 2200,

        TYPING_STOP_DELAY: 3900,

        DRAFT_DELAY: 900,

        SEARCH_DELAY: 350,

        SCROLL_THRESHOLD: 120,

        HISTORY_THRESHOLD: 180,

        SEARCH_LIMIT: 50,

        FAVORITES_LIMIT: 40,

        LONG_PRESS_DELAY: 520
    });

    Chat.config = CONFIG;

    // =========================================================
    // 03. CHAT STATE
    // =========================================================

    const chat = {
        initialized: false,
        started: false,

        generation: 0,
        conversationGeneration: 0,

        peerId: null,
        peer: null,

        section: "chats",
        filter: "all",

        searchQuery: "",

        searchUsers: [],
        searchHasMore: false,
        searchBefore: null,

        searchGeneration: 0,

        searchLoading: false,

        searchController: null,

        listLoading: false,
        listRequest: null,
        listRefreshPending: false,

        listTimer: null,

        conversationController: null,

        messages: new Map(),
        messageElements: new Map(),

        pendingMessages: new Map(),

        oldestId: null,
        newestId: null,

        historyHasMore: false,
        historyLoading: false,

        eventCursor: 0,
        eventsLoading: false,
        eventTimer: null,

        readTimer: null,
        lastReadId: 0,

        selectedMessageId: null,

        replyTo: null,
        editing: null,

        pinnedMessage: null,

        newMessages: 0,

        typingTimer: null,
        typingPollTimer: null,
        typingStopTimer: null,
        typingActive: false,

        draftTimer: null,
        draftRevision: 0,
        draftSaving: false,
        draftDirty: false,

        searchResults: [],
        searchIndex: -1,
        messageSearchBefore: null,
        messageSearchHasMore: false,
        messageSearchGeneration: 0,

        favorites: [],
        favoritesBefore: null,
        favoritesHasMore: false,
        favoritesLoading: false,

        reactions: [],

        longPressTimer: null,

        blocked: false,
        blockedByMe: false,

        sending: false,

        scrollingToMessage: false
    };

    Chat.state = chat;

    // =========================================================
    // 04. CHAT HELPERS
    // =========================================================

    function validId(input) {
        const number = Number(input);

        return Number.isSafeInteger(number) &&
            number > 0;
    }

    function sameId(first, second) {
        if (!validId(first) || !validId(second)) {
            return false;
        }

        return Number(first) === Number(second);
    }

    function isOwnChat(peerId = chat.peerId) {
        return sameId(
            peerId,
            state.me?.id
        );
    }

    function conversationActive(
        peerId,
        generation
    ) {
        return (
            state.authenticated &&
            chat.started &&
            sameId(chat.peerId, peerId) &&
            chat.conversationGeneration === generation
        );
    }

    function findConversation(peerId) {
        return state.chats.find(
            (item) => sameId(item.id, peerId)
        ) || null;
    }

    function activeConversationVisible() {
        if (!chat.peerId) {
            return false;
        }

        if ($("conversation")?.hidden) {
            return false;
        }

        if (
            isMobile() &&
            !$("appScreen")?.classList.contains(
                "chat-open"
            )
        ) {
            return false;
        }

        return true;
    }

    function canReadConversation() {
        return (
            state.authenticated &&
            !document.hidden &&
            document.hasFocus() &&
            activeConversationVisible() &&
            !document.querySelector("dialog[open]")
        );
    }

    function conversationName(user) {
        if (sameId(user?.id, state.me?.id)) {
            return "Сохранённые сообщения";
        }

        return displayName(user);
    }

    function getPeerUsername(user) {
        return user?.username
            ? `@${user.username}`
            : "";
    }

    function getConversationAvatar(user) {
        if (!user) {
            return null;
        }

        if (isOwnChat(user.id)) {
            return state.profile || state.me;
        }

        return user;
    }

    function normalizeConversation(item) {
        return {
            ...item,

            id: Number(item.id),

            unread_count: Math.max(
                0,
                Number(item.unread_count) || 0
            ),

            pinned: bool(item.pinned),
            archived: bool(item.archived),
            muted: bool(item.muted),

            is_online: bool(item.is_online),

            alias: item.alias || "",

            draft: item.draft || "",

            draft_revision: Math.max(
                0,
                Number(item.draft_revision) || 0
            )
        };
    }

    Object.assign(Chat, {
        validId,
        sameId,
        isOwnChat,
        findConversation,
        activeConversationVisible,
        canReadConversation,
        conversationName
    });

    // =========================================================
    // 05. MESSAGE PREVIEW HELPERS
    // =========================================================

    function attachmentLabel(
        kind,
        filename = ""
    ) {
        const normalized = String(
            filename || ""
        ).toLowerCase();

        if (
            kind === "voice" ||
            (
                kind === "audio" &&
                normalized.startsWith("voice-")
            )
        ) {
            return "🎙 Голосовое сообщение";
        }

        if (
            kind === "circle" ||
            (
                kind === "video" &&
                normalized.startsWith("circle-")
            )
        ) {
            return "◉ Видеокружок";
        }

        switch (kind) {
            case "image":
                return "📷 Фотография";

            case "video":
                return "🎬 Видеозапись";

            case "audio":
                return "🎵 Аудиозапись";

            case "file":
                return filename
                    ? `📎 ${filename}`
                    : "📎 Документ";

            default:
                return "";
        }
    }

    function messagePreview(
        message,
        length = 100
    ) {
        if (!message) {
            return "";
        }

        const body = String(
            message.body ??
            message.last_body ??
            ""
        ).trim();

        const attachment =
            message.attachment ||
            message.attachments?.[0] ||
            null;

        const kind =
            attachment?.kind ||
            message.kind ||
            message.last_kind;

        const filename =
            attachment?.filename ||
            message.filename ||
            message.last_filename ||
            "";

        const label = attachmentLabel(
            kind,
            filename
        );

        const cleaned = body.replace(
            /\s+/g,
            " "
        );

        if (label && cleaned) {
            return truncate(
                `${label} · ${cleaned}`,
                length
            );
        }

        if (label) {
            return truncate(
                label,
                length
            );
        }

        return truncate(
            cleaned,
            length
        );
    }

    function conversationPreview(item) {
        if (!item) {
            return "";
        }

        if (item.draft?.trim()) {
            return truncate(
                item.draft
                    .trim()
                    .replace(/\s+/g, " "),
                90
            );
        }

        const preview = messagePreview(
            item,
            100
        );

        if (!preview) {
            return "Нет сообщений";
        }

        if (
            sameId(
                item.last_sender,
                state.me?.id
            ) &&
            !isOwnChat(item.id)
        ) {
            return `Вы: ${preview}`;
        }

        return preview;
    }

    Object.assign(Chat, {
        attachmentLabel,
        messagePreview,
        conversationPreview
    });

    // =========================================================
    // 06. SAVED MESSAGES
    // =========================================================

    function savedConversation() {
        const user = state.profile || state.me;

        if (!user?.id) {
            return null;
        }

        const saved = state.saved;

        return {
            id: Number(user.id),

            username: user.username,

            display_name:
                "Сохранённые сообщения",

            avatar_data:
                user.avatar_data || "",

            last_id:
                saved?.id || null,

            last_body:
                saved?.body || "",

            last_at:
                saved?.created_at || null,

            last_kind:
                saved?.kind || null,

            last_sender:
                user.id,

            last_filename:
                saved?.filename || "",

            unread_count: 0,

            pinned: false,
            muted: false,
            archived: false,

            is_online: false,

            saved: true
        };
    }

    function openSavedMessages() {
        if (!state.me?.id) {
            return;
        }

        return openConversation(
            Number(state.me.id)
        );
    }

    Chat.savedConversation =
        savedConversation;

    Chat.openSaved =
        openSavedMessages;

    // =========================================================
    // 07. TOTAL UNREAD COUNTER
    // =========================================================

    function updateUnreadCounter() {
        let total = 0;
        let notificationTotal = 0;

        for (const item of state.chats) {
            const unread = Math.max(
                0,
                Number(item.unread_count) || 0
            );

            total += unread;

            if (
                !bool(item.muted) &&
                !bool(item.archived)
            ) {
                notificationTotal += unread;
            }
        }

        const counter = $("totalUnread");

        if (counter) {
            counter.textContent =
                total > 999
                    ? "999+"
                    : String(total);

            counter.title =
                `Непрочитанных сообщений: ${total}`;

            counter.hidden = total <= 0;
        }

        document.title = notificationTotal > 0
            ? `(${notificationTotal > 999
                ? "999+"
                : notificationTotal}) ZERO — Aurora`
            : "ZERO — Aurora";

        emit("unread:updated", {
            total,
            notificationTotal
        });
    }

    function setConversationUnread(
        peerId,
        count
    ) {
        const item = findConversation(peerId);

        if (!item) {
            return;
        }

        item.unread_count = Math.max(
            0,
            Number(count) || 0
        );

        updateUnreadCounter();

        const container = $("chatList");

        if (!container) {
            return;
        }

        const row = container.querySelector(
            `[data-peer-id="${Number(peerId)}"]`
        );

        if (!row) {
            return;
        }

        const badge = row.querySelector(
            ".unread-badge"
        );

        if (badge) {
            badge.textContent =
                item.unread_count > 999
                    ? "999+"
                    : String(item.unread_count);

            badge.hidden =
                item.unread_count <= 0;
        }

        row.classList.toggle(
            "has-unread",
            item.unread_count > 0
        );

        if (
            chat.filter === "unread" &&
            item.unread_count === 0
        ) {
            renderConversationList();
        }
    }

    Object.assign(Chat, {
        updateUnreadCounter,
        setConversationUnread
    });

    // =========================================================
    // 08. CONVERSATION SORTING
    // =========================================================

    function dateTimestamp(input) {
        const date = Z.parseDate(input);

        return date
            ? date.getTime()
            : 0;
    }

    function sortConversations(items) {
        return [...items].sort(
            (first, second) => {
                const firstPinned =
                    bool(first.pinned);

                const secondPinned =
                    bool(second.pinned);

                if (firstPinned !== secondPinned) {
                    return firstPinned ? -1 : 1;
                }

                if (firstPinned && secondPinned) {
                    const pinnedDifference =
                        dateTimestamp(second.pinned_at) -
                        dateTimestamp(first.pinned_at);

                    if (pinnedDifference !== 0) {
                        return pinnedDifference;
                    }
                }

                const dateDifference =
                    dateTimestamp(second.last_at) -
                    dateTimestamp(first.last_at);

                if (dateDifference !== 0) {
                    return dateDifference;
                }

                return (
                    Number(second.last_id || 0) -
                    Number(first.last_id || 0)
                );
            }
        );
    }

    function normalizedSearch(input) {
        return String(input || "")
            .trim()
            .replace(/^@/, "")
            .toLocaleLowerCase("ru-RU")
            .replace(/ё/g, "е");
    }

    function matchesConversation(
        item,
        search
    ) {
        if (!search) {
            return true;
        }

        const fields = [
            item.username,
            item.display_name,
            item.alias,
            item.last_body,
            item.status
        ];

        return fields.some((field) =>
            normalizedSearch(field)
                .includes(search)
        );
    }

    function filteredConversations() {
        const search = normalizedSearch(
            chat.searchQuery
        );

        let items = state.chats.filter(
            (item) => {
                if (chat.section === "archive") {
                    return bool(item.archived);
                }

                if (chat.section === "contacts") {
                    return false;
                }

                if (
                    bool(item.archived) &&
                    !search
                ) {
                    return false;
                }

                return true;
            }
        );

        if (chat.filter === "unread") {
            items = items.filter(
                (item) =>
                    Number(item.unread_count) > 0
            );
        }

        if (chat.filter === "pinned") {
            items = items.filter(
                (item) => bool(item.pinned)
            );
        }

        if (search) {
            items = items.filter(
                (item) =>
                    matchesConversation(
                        item,
                        search
                    )
            );
        }

        if (
            chat.section === "chats" &&
            chat.filter === "all" &&
            state.saved
        ) {
            const saved = savedConversation();

            if (
                saved &&
                matchesConversation(saved, search)
            ) {
                items.push(saved);
            }
        }

        return sortConversations(items);
    }

    Object.assign(Chat, {
        sortConversations,
        filteredConversations
    });

    // =========================================================
    // 09. CHAT LIST ITEM
    // =========================================================

    function createConversationItem(
        item,
        options = {}
    ) {
        const {
            searchResult = false
        } = options;

        const row = cloneTemplate(
            "chatItemTemplate"
        );

        const id = Number(item.id);

        row.dataset.peerId = String(id);

        row.dataset.searchResult =
            searchResult ? "1" : "0";

        if (row.tagName === "BUTTON") {
            row.type = "button";
        }

        const avatar = row.querySelector(
            ".avatar"
        );

        const name = row.querySelector(
            ".chat-item-name"
        );

        const time = row.querySelector(
            ".chat-item-time"
        );

        const preview = row.querySelector(
            ".chat-item-preview"
        );

        const unread = row.querySelector(
            ".unread-badge"
        );

        const pinned = row.querySelector(
            ".chat-pinned"
        );

        const muted = row.querySelector(
            ".chat-muted"
        );

        const dot = row.querySelector(
            ".online-dot"
        );

        const own = isOwnChat(id);

        const selected =
            sameId(chat.peerId, id) &&
            activeConversationVisible();

        const itemName = own
            ? "Сохранённые сообщения"
            : displayName(item);

        row.classList.toggle(
            "active",
            selected
        );

        row.classList.toggle(
            "selected",
            selected
        );

        row.classList.toggle(
            "has-unread",
            Number(item.unread_count) > 0
        );

        row.classList.toggle(
            "is-pinned",
            bool(item.pinned)
        );

        row.classList.toggle(
            "is-muted",
            bool(item.muted)
        );

        row.classList.toggle(
            "is-archived",
            bool(item.archived)
        );

        row.classList.toggle(
            "saved-chat",
            own
        );

        row.setAttribute(
            "aria-label",
            itemName
        );

        row.setAttribute(
            "aria-pressed",
            String(selected)
        );

        if (avatar) {
            renderAvatar(
                avatar,
                getConversationAvatar(item),
                {
                    saved: own,
                    ring: true
                }
            );
        }

        if (name) {
            name.textContent = itemName;
            name.title = itemName;
        }

        if (time) {
            time.textContent =
                !searchResult && item.last_at
                    ? chatTime(item.last_at)
                    : "";

            time.hidden =
                searchResult || !item.last_at;

            if (item.last_at) {
                time.title = formatDate(
                    item.last_at,
                    true
                );
            }
        }

        if (preview) {
            preview.replaceChildren();

            if (searchResult) {
                const username =
                    getPeerUsername(item);

                preview.textContent =
                    username ||
                    item.status ||
                    "Пользователь ZERO";
            } else if (item.draft?.trim()) {
                const draftLabel = create(
                    "span",
                    "draft-label",
                    "Черновик: "
                );

                draftLabel.style.color =
                    "#c6a8ff";

                draftLabel.style.fontWeight =
                    "600";

                const draftText = create(
                    "span",
                    "",
                    conversationPreview(item)
                );

                preview.append(
                    draftLabel,
                    draftText
                );
            } else {
                preview.textContent =
                    conversationPreview(item);
            }

            preview.title =
                preview.textContent || "";
        }

        if (unread) {
            const count = Math.max(
                0,
                Number(item.unread_count) || 0
            );

            unread.textContent =
                count > 999
                    ? "999+"
                    : String(count);

            unread.hidden =
                searchResult || count <= 0;

            unread.classList.toggle(
                "muted",
                bool(item.muted)
            );
        }

        if (pinned) {
            pinned.hidden =
                searchResult ||
                !bool(item.pinned);

            pinned.title = "Закреплённый чат";

            if (!pinned.textContent.trim()) {
                pinned.textContent = "⌖";
            }
        }

        if (muted) {
            muted.hidden =
                searchResult ||
                !bool(item.muted);

            muted.title =
                "Уведомления отключены";

            if (!muted.textContent.trim()) {
                muted.textContent = "🔕";
            }
        }

        if (dot) {
            const online =
                !own &&
                bool(item.is_online) &&
                !bool(item.blocked_by_me) &&
                !bool(item.blocked_me);

            dot.hidden = !online;

            if (online) {
                dot.style.backgroundColor =
                    Z.safeColor(
                        item.online_color,
                        "#62dfa0"
                    );

                dot.title = "В сети";
            }
        }

        row.addEventListener(
            "click",
            () => {
                if (
                    row.dataset.longPressed === "1"
                ) {
                    delete row.dataset.longPressed;

                    return;
                }

                openConversation(id, {
                    preview: item
                }).catch(reportError);
            }
        );

        if (!own && !searchResult) {
            bindConversationMenu(
                row,
                item
            );
        }

        return row;
    }

    Chat.createConversationItem =
        createConversationItem;

    // =========================================================
    // 10. SIDEBAR RENDERING
    // =========================================================

    function renderConversationList() {
        const container = $("chatList");

        if (!container) {
            return;
        }

        const items = filteredConversations();

        const fragment =
            document.createDocumentFragment();

        const scrollContainer =
            $("sidebarContent");

        const previousScrollTop =
            scrollContainer?.scrollTop || 0;

        for (const item of items) {
            fragment.appendChild(
                createConversationItem(item)
            );
        }

        container.replaceChildren(fragment);

        visible(
            container,
            chat.section !== "contacts"
        );

        if (scrollContainer) {
            scrollContainer.scrollTop =
                previousScrollTop;
        }

        updateUnreadCounter();

        updateSidebarEmpty();
    }

    function updateConversationSelection() {
        $$(
            "#chatList [data-peer-id], " +
            "#userSearchResults [data-peer-id]"
        ).forEach((row) => {
            const selected =
                sameId(
                    row.dataset.peerId,
                    chat.peerId
                ) &&
                activeConversationVisible();

            row.classList.toggle(
                "active",
                selected
            );

            row.classList.toggle(
                "selected",
                selected
            );

            row.setAttribute(
                "aria-pressed",
                String(selected)
            );
        });
    }

    function updateSidebarEmpty() {
        const empty = $("sidebarEmpty");

        if (!empty) {
            return;
        }

        const hasConversations =
            chat.section !== "contacts" &&
            Boolean(
                $("chatList")
                    ?.querySelector("[data-peer-id]")
            );

        const hasUsers = Boolean(
            $("userSearchResults")
                ?.querySelector("[data-peer-id]")
        );

        const loading =
            chat.searchLoading ||
            (
                chat.listLoading &&
                state.chats.length === 0
            );

        if (
            hasConversations ||
            hasUsers ||
            loading
        ) {
            hide(empty);

            return;
        }

        let title = "Здесь пока нет чатов";

        let description =
            "Найдите пользователя и начните общение.";

        if (chat.searchQuery.trim()) {
            title = "Ничего не найдено";

            description =
                "Проверьте имя или логин пользователя.";
        } else if (chat.section === "archive") {
            title = "Архив пуст";

            description =
                "Здесь появятся архивированные чаты.";
        } else if (chat.section === "contacts") {
            title = "Пользователи не найдены";

            description =
                "Попробуйте поиск по логину.";
        } else if (chat.filter === "unread") {
            title = "Всё прочитано";

            description =
                "У вас нет непрочитанных сообщений.";
        } else if (chat.filter === "pinned") {
            title = "Нет закреплённых чатов";

            description =
                "Закрепите важные диалоги.";
        }

        const titleElement = empty.querySelector(
            "h2, h3, h4, strong, .empty-title"
        );

        const descriptionElement = empty.querySelector(
            "p, .empty-description, .empty-text"
        );

        if (titleElement) {
            titleElement.textContent = title;
        }

        if (descriptionElement) {
            descriptionElement.textContent =
                description;
        }

        if (
            !titleElement &&
            !descriptionElement
        ) {
            let dynamicText = empty.querySelector(
                ".zero-empty-description"
            );

            if (!dynamicText) {
                dynamicText = create(
                    "div",
                    "zero-empty-description"
                );

                empty.appendChild(
                    dynamicText
                );
            }

            dynamicText.textContent =
                `${title}. ${description}`;
        }

        show(empty);
    }

    function refreshSidebarTitle() {
        const titles = {
            chats: "Чаты",
            archive: "Архив",
            contacts: "Пользователи"
        };

        text(
            "sidebarTitle",
            titles[chat.section] || "Чаты"
        );

        const search = $("globalSearch");

        if (search) {
            search.placeholder =
                chat.section === "contacts"
                    ? "Имя или @логин"
                    : chat.section === "archive"
                        ? "Поиск в архиве"
                        : "Поиск";
        }

        visible(
            "chatFilters",
            chat.section !== "contacts"
        );
    }

    Object.assign(Chat, {
        renderList: renderConversationList,
        updateConversationSelection,
        updateSidebarEmpty
    });

    // =========================================================
    // 11. CHAT LIST API
    // =========================================================

    async function refreshConversations(
        options = {}
    ) {
        const {
            silent = true
        } = options;

        if (
            !chat.started ||
            !state.authenticated
        ) {
            return;
        }

        if (chat.listRequest) {
            chat.listRefreshPending = true;

            return chat.listRequest;
        }

        const generation = chat.generation;

        const previousPeer = chat.peerId;

        chat.listLoading = true;

        if (
            !silent ||
            state.chats.length === 0
        ) {
            show("sidebarLoading");
        }

        updateSidebarEmpty();

        const request = (async () => {
            try {
                const result = await get(
                    "/api/chats"
                );

                if (
                    generation !== chat.generation ||
                    !chat.started ||
                    !state.authenticated
                ) {
                    return;
                }

                const conversations =
                    Array.isArray(result.chats)
                        ? result.chats
                        : [];

                state.chats = conversations
                    .filter((item) =>
                        validId(item.id)
                    )
                    .map(normalizeConversation);

                state.saved =
                    result.saved || null;

                if (
                    sameId(previousPeer, chat.peerId) &&
                    chat.peer &&
                    !isOwnChat()
                ) {
                    const updated =
                        findConversation(
                            chat.peerId
                        );

                    if (updated) {
                        chat.peer = {
                            ...chat.peer,

                            alias: updated.alias,

                            is_online:
                                updated.is_online,

                            last_seen:
                                updated.last_seen,

                            muted:
                                updated.muted,

                            archived:
                                updated.archived,

                            pinned:
                                updated.pinned,

                            avatar_data:
                                updated.avatar_data,

                            display_name:
                                updated.display_name,

                            online_text:
                                updated.online_text,

                            offline_text:
                                updated.offline_text,

                            online_color:
                                updated.online_color,

                            offline_color:
                                updated.offline_color
                        };

                        if (state.activePeer) {
                            state.activePeer =
                                chat.peer;
                        }

                        renderConversationHeader();
                    }
                }

                renderConversationList();

                if (
                    chat.section === "contacts" ||
                    chat.searchQuery.trim()
                ) {
                    renderUserSearchResults();
                }

                emit("chats:updated", {
                    chats: state.chats,
                    saved: state.saved
                });
            } catch (error) {
                if (
                    error.name === "AbortError" ||
                    error.status === 401
                ) {
                    return;
                }

                if (!silent) {
                    reportError(error);
                }
            } finally {
                if (
                    generation === chat.generation
                ) {
                    chat.listLoading = false;

                    hide("sidebarLoading");

                    updateSidebarEmpty();
                }
            }
        })();

        chat.listRequest = request;

        try {
            await request;
        } finally {
            if (chat.listRequest === request) {
                chat.listRequest = null;

                if (
                    chat.listRefreshPending &&
                    chat.started
                ) {
                    chat.listRefreshPending = false;

                    refreshConversations()
                        .catch(reportError);
                }
            }
        }
    }

    function scheduleConversationRefresh() {
        clearTimeout(chat.listTimer);

        if (!chat.started) {
            return;
        }

        const delay = document.hidden
            ? CONFIG.CHAT_BACKGROUND_INTERVAL
            : CONFIG.CHAT_REFRESH_INTERVAL;

        chat.listTimer = setTimeout(
            async () => {
                try {
                    if (
                        state.authenticated &&
                        navigator.onLine
                    ) {
                        await refreshConversations();
                    }
                } finally {
                    if (chat.started) {
                        scheduleConversationRefresh();
                    }
                }
            },
            delay
        );
    }

    Chat.refresh = refreshConversations;

    // =========================================================
    // 12. FILTERS
    // =========================================================

    function setChatFilter(filter = "all") {
        const filters = [
            "all",
            "unread",
            "pinned"
        ];

        if (!filters.includes(filter)) {
            filter = "all";
        }

        chat.filter = filter;

        state.currentFilter = filter;

        $$(
            "#chatFilters [data-filter]"
        ).forEach((button) => {
            const active =
                button.dataset.filter === filter;

            button.classList.toggle(
                "active",
                active
            );

            button.setAttribute(
                "aria-pressed",
                String(active)
            );
        });

        renderConversationList();

        if ($("sidebarContent")) {
            $("sidebarContent").scrollTop = 0;
        }

        emit("chat:filter", {
            filter
        });
    }

    function initChatFilters() {
        $$(
            "#chatFilters [data-filter]"
        ).forEach((button) => {
            button.addEventListener(
                "click",
                () => {
                    setChatFilter(
                        button.dataset.filter
                    );
                }
            );
        });
    }

    Chat.filter = setChatFilter;

    // =========================================================
    // 13. USER SEARCH
    // =========================================================

    function cancelUserSearch() {
        chat.searchGeneration += 1;

        if (chat.searchController) {
            chat.searchController.abort();

            chat.searchController = null;
        }

        chat.searchLoading = false;

        searchUsersDebounced.cancel();
    }

    function resetUserSearch() {
        cancelUserSearch();

        chat.searchUsers = [];

        chat.searchBefore = null;
        chat.searchHasMore = false;

        clear("userSearchResults");

        hide("userSearchResults");
    }

    async function searchUsers(
        append = false
    ) {
        if (
            !state.authenticated ||
            !chat.started
        ) {
            return;
        }

        const search = chat.searchQuery
            .trim()
            .replace(/^@/, "");

        if (
            !search &&
            chat.section !== "contacts"
        ) {
            resetUserSearch();

            updateSidebarEmpty();

            return;
        }

        if (chat.section === "archive") {
            return;
        }

        if (append && chat.searchLoading) {
            return;
        }

        if (!append) {
            resetUserSearch();
        }

        const generation =
            ++chat.searchGeneration;

        const controller =
            new AbortController();

        chat.searchController = controller;

        chat.searchLoading = true;

        updateSidebarEmpty();

        if (chat.section === "contacts") {
            show("sidebarLoading");
        }

        try {
            const result = await get(
                query(
                    "/api/users",
                    {
                        q: search.slice(0, 100),

                        before: append
                            ? chat.searchBefore
                            : null
                    }
                ),
                {
                    signal: controller.signal
                }
            );

            if (
                generation !== chat.searchGeneration ||
                !chat.started
            ) {
                return;
            }

            const users = Array.isArray(
                result.users
            )
                ? result.users
                : [];

            const existing = new Map();

            if (append) {
                for (const user of chat.searchUsers) {
                    existing.set(
                        Number(user.id),
                        user
                    );
                }
            }

            for (const user of users) {
                if (
                    !validId(user.id) ||
                    sameId(
                        user.id,
                        state.me?.id
                    )
                ) {
                    continue;
                }

                existing.set(
                    Number(user.id),
                    user
                );
            }

            chat.searchUsers = Array.from(
                existing.values()
            );

            const lastUser =
                users[users.length - 1];

            const nextBefore =
                result.next_before ??
                lastUser?.id ??
                null;

            chat.searchHasMore =
                bool(result.has_more) &&
                validId(nextBefore) &&
                (
                    !append ||
                    Number(nextBefore) !==
                        Number(chat.searchBefore)
                );

            chat.searchBefore = nextBefore;

            renderUserSearchResults();
        } catch (error) {
            if (
                error.name !== "AbortError" &&
                error.status !== 401
            ) {
                reportError(error);
            }
        } finally {
            if (
                generation === chat.searchGeneration
            ) {
                chat.searchController = null;

                chat.searchLoading = false;

                if (!chat.listLoading) {
                    hide("sidebarLoading");
                }

                updateSidebarEmpty();
            }
        }
    }

    const searchUsersDebounced = debounce(
        () => {
            searchUsers(false)
                .catch(reportError);
        },
        CONFIG.SEARCH_DELAY
    );

    function renderUserSearchResults() {
        const container = $(
            "userSearchResults"
        );

        if (!container) {
            return;
        }

        clear(container);

        if (
            chat.section === "archive" ||
            (
                !chat.searchQuery.trim() &&
                chat.section !== "contacts"
            )
        ) {
            hide(container);

            return;
        }

        const displayedChatIds = new Set(
            filteredConversations().map(
                (item) => Number(item.id)
            )
        );

        const users = chat.searchUsers.filter(
            (user) => {
                if (
                    sameId(
                        user.id,
                        state.me?.id
                    )
                ) {
                    return false;
                }

                if (chat.section === "contacts") {
                    return true;
                }

                return !displayedChatIds.has(
                    Number(user.id)
                );
            }
        );

        if (
            users.length === 0 &&
            !chat.searchHasMore
        ) {
            hide(container);

            updateSidebarEmpty();

            return;
        }

        const fragment =
            document.createDocumentFragment();

        if (
            chat.section !== "contacts" &&
            users.length > 0
        ) {
            const title = create(
                "div",
                "search-section-title",
                "Пользователи"
            );

            title.style.padding =
                "16px 18px 8px";

            title.style.fontSize = "12px";
            title.style.fontWeight = "600";
            title.style.opacity = "0.65";

            fragment.appendChild(title);
        }

        for (const user of users) {
            const conversation =
                findConversation(user.id);

            const item = {
                ...conversation,
                ...user,

                alias:
                    conversation?.alias || ""
            };

            fragment.appendChild(
                createConversationItem(
                    item,
                    {
                        searchResult: true
                    }
                )
            );
        }

        if (chat.searchHasMore) {
            const moreButton = create(
                "button",
                "secondary-button search-load-more",
                "Показать ещё"
            );

            moreButton.type = "button";

            moreButton.style.display = "block";

            moreButton.style.margin =
                "12px auto 22px";

            moreButton.addEventListener(
                "click",
                async () => {
                    if (chat.searchLoading) {
                        return;
                    }

                    Z.setBusy(
                        moreButton,
                        true
                    );

                    try {
                        await searchUsers(true);
                    } finally {
                        Z.setBusy(
                            moreButton,
                            false
                        );
                    }
                }
            );

            fragment.appendChild(moreButton);
        }

        container.appendChild(fragment);

        show(container);

        updateSidebarEmpty();
    }

    function handleGlobalSearch() {
        const current = value(
            "globalSearch"
        ).slice(0, 100);

        chat.searchQuery = current;

        visible(
            "clearGlobalSearch",
            Boolean(current.trim())
        );

        cancelUserSearch();

        chat.searchUsers = [];

        chat.searchBefore = null;
        chat.searchHasMore = false;

        clear("userSearchResults");

        hide("userSearchResults");

        renderConversationList();

        if ($("sidebarContent")) {
            $("sidebarContent").scrollTop = 0;
        }

        if (chat.section === "archive") {
            updateSidebarEmpty();

            return;
        }

        if (
            current.trim() ||
            chat.section === "contacts"
        ) {
            chat.searchLoading = true;

            updateSidebarEmpty();

            searchUsersDebounced();
        } else {
            chat.searchLoading = false;

            updateSidebarEmpty();
        }
    }

    function clearGlobalSearch() {
        setValue(
            "globalSearch",
            ""
        );

        chat.searchQuery = "";

        hide("clearGlobalSearch");

        resetUserSearch();

        renderConversationList();

        if (chat.section === "contacts") {
            searchUsers()
                .catch(reportError);
        }
    }

    function initGlobalSearch() {
        listen(
            "globalSearch",
            "input",
            handleGlobalSearch
        );

        listen(
            "globalSearch",
            "keydown",
            (event) => {
                if (event.key !== "Enter") {
                    return;
                }

                if (event.isComposing) {
                    return;
                }

                const firstResult =
                    $("chatList")?.querySelector(
                        "[data-peer-id]"
                    ) ||
                    $("userSearchResults")
                        ?.querySelector(
                            "[data-peer-id]"
                        );

                if (firstResult) {
                    event.preventDefault();

                    firstResult.click();
                }
            }
        );

        listen(
            "clearGlobalSearch",
            "click",
            () => {
                clearGlobalSearch();

                focusInput("globalSearch");
            }
        );
    }

    Object.assign(Chat, {
        searchUsers,
        clearSearch: clearGlobalSearch
    });

    // =========================================================
    // 14. SIDEBAR SECTIONS
    // =========================================================

    async function changeSection(
        section = "chats"
    ) {
        const allowed = [
            "chats",
            "archive",
            "contacts"
        ];

        if (!allowed.includes(section)) {
            section = "chats";
        }

        chat.section = section;

        state.currentSection = section;

        Z.markNavigation(section);

        closeMenus();

        resetUserSearch();

        chat.searchQuery = "";

        setValue("globalSearch", "");

        hide("clearGlobalSearch");

        refreshSidebarTitle();

        setChatFilter("all");

        if (isMobile()) {
            backToSidebar();
        }

        if (section === "contacts") {
            await searchUsers(false);
        } else {
            await refreshConversations({
                silent: true
            });
        }

        emit("chat:section", {
            section
        });
    }

    Chat.section = changeSection;

    // =========================================================
    // 15. CHAT SETTINGS
    // =========================================================

    async function updateChatSettings(
        peerId,
        changes
    ) {
        const id = Number(peerId);

        if (
            !validId(id) ||
            isOwnChat(id)
        ) {
            return null;
        }

        const allowed = [
            "pinned",
            "archived",
            "muted",
            "alias"
        ];

        const data = {};

        for (const [key, setting] of Object.entries(
            changes || {}
        )) {
            if (!allowed.includes(key)) {
                continue;
            }

            if (key === "alias") {
                data.alias = String(
                    setting || ""
                ).trim().slice(0, 40);
            } else {
                data[key] = Boolean(setting);
            }
        }

        if (Object.keys(data).length === 0) {
            return null;
        }

        const result = await patch(
            `/api/chats/${id}/settings`,
            data
        );

        const settings = {
            ...data,
            ...(result.settings || {})
        };

        const item = findConversation(id);

        if (item) {
            Object.assign(
                item,
                settings
            );
        }

        if (
            sameId(chat.peerId, id) &&
            chat.peer
        ) {
            Object.assign(
                chat.peer,
                settings
            );

            state.activePeer = chat.peer;

            renderConversationHeader();
        }

        renderConversationList();

        emit("chat:settings", {
            peerId: id,
            settings
        });

        await refreshConversations();

        return settings;
    }

    async function togglePinnedChat(peerId) {
        const item =
            findConversation(peerId) ||
            (
                sameId(chat.peerId, peerId)
                    ? chat.peer
                    : null
            );

        if (!item) {
            return;
        }

        const pinned = !bool(item.pinned);

        await updateChatSettings(
            peerId,
            { pinned }
        );

        toast(
            pinned
                ? "Чат закреплён."
                : "Чат откреплён.",
            "success"
        );
    }

    async function toggleArchivedChat(peerId) {
        const item =
            findConversation(peerId) ||
            (
                sameId(chat.peerId, peerId)
                    ? chat.peer
                    : null
            );

        if (!item) {
            return;
        }

        const archived = !bool(
            item.archived
        );

        await updateChatSettings(
            peerId,
            { archived }
        );

        if (
            archived &&
            sameId(chat.peerId, peerId) &&
            isMobile()
        ) {
            backToSidebar();
        }

        toast(
            archived
                ? "Чат перемещён в архив."
                : "Чат возвращён из архива.",
            "success"
        );
    }

    Object.assign(Chat, {
        updateSettings: updateChatSettings,
        togglePinned: togglePinnedChat,
        toggleArchived: toggleArchivedChat
    });

    // =========================================================
    // 16. CONVERSATION CONTEXT MENU
    // =========================================================

    let contextPeerId = null;

    function menuButton(action) {
        return $("chatContextMenu")
            ?.querySelector(
                `[data-chat-action="${action}"]`
            );
    }

    function updateMenuButton(
        action,
        title,
        enabled = true
    ) {
        const button = menuButton(action);

        if (!button) {
            return;
        }

        button.hidden = !enabled;

        if (!title) {
            return;
        }

        const label = button.querySelector(
            ".label, .menu-label, [data-label]"
        );

        if (label) {
            label.textContent = title;
        } else {
            const icon = button.querySelector(
                "[data-icon], svg, .icon"
            );

            if (icon) {
                const preserved = icon.cloneNode(
                    true
                );

                button.replaceChildren(
                    preserved,
                    document.createTextNode(
                        ` ${title}`
                    )
                );
            } else {
                button.textContent = title;
            }
        }

        button.setAttribute(
            "aria-label",
            title
        );
    }

    function prepareConversationMenu(peerId) {
        const id = Number(peerId);

        const item =
            findConversation(id) ||
            (
                sameId(chat.peerId, id)
                    ? chat.peer
                    : null
            );

        contextPeerId = id;

        const own = isOwnChat(id);

        updateMenuButton(
            "profile",
            "Профиль",
            !own
        );

        updateMenuButton(
            "pin",
            bool(item?.pinned)
                ? "Открепить чат"
                : "Закрепить чат",
            !own
        );

        updateMenuButton(
            "mute",
            bool(item?.muted)
                ? "Включить уведомления"
                : "Отключить уведомления",
            !own
        );

        updateMenuButton(
            "archive",
            bool(item?.archived)
                ? "Вернуть из архива"
                : "Переместить в архив",
            !own
        );

        updateMenuButton(
            "alias",
            "Изменить имя",
            !own
        );

        updateMenuButton(
            "search",
            "Поиск сообщений"
        );

        updateMenuButton(
            "gallery",
            "Медиа и файлы"
        );

        updateMenuButton(
            "theme",
            "Оформление чата"
        );

        updateMenuButton(
            "block",
            bool(item?.blocked_by_me)
                ? "Разблокировать"
                : "Заблокировать",
            !own
        );
    }

    function showConversationMenu(
        peerId,
        anchorOrX,
        y = null
    ) {
        if (!validId(peerId)) {
            return;
        }

        prepareConversationMenu(
            peerId
        );

        positionPopup(
            "chatContextMenu",
            anchorOrX,
            y
        );
    }

    function bindConversationMenu(
        row,
        item
    ) {
        let timer = null;
        let startX = 0;
        let startY = 0;

        function cancelLongPress() {
            clearTimeout(timer);

            timer = null;
        }

        row.addEventListener(
            "contextmenu",
            (event) => {
                event.preventDefault();

                cancelLongPress();

                showConversationMenu(
                    item.id,
                    event.clientX,
                    event.clientY
                );
            }
        );

        row.addEventListener(
            "pointerdown",
            (event) => {
                if (
                    event.pointerType !== "touch" &&
                    event.pointerType !== "pen"
                ) {
                    return;
                }

                startX = event.clientX;
                startY = event.clientY;

                cancelLongPress();

                timer = setTimeout(() => {
                    if (!row.isConnected) {
                        return;
                    }

                    row.dataset.longPressed = "1";

                    showConversationMenu(
                        item.id,
                        startX,
                        startY
                    );

                    if (navigator.vibrate) {
                        navigator.vibrate(20);
                    }

                    setTimeout(() => {
                        delete row.dataset.longPressed;
                    }, 850);
                }, CONFIG.LONG_PRESS_DELAY);
            },
            { passive: true }
        );

        row.addEventListener(
            "pointermove",
            (event) => {
                const distanceX = Math.abs(
                    event.clientX - startX
                );

                const distanceY = Math.abs(
                    event.clientY - startY
                );

                if (
                    distanceX > 10 ||
                    distanceY > 10
                ) {
                    cancelLongPress();
                }
            },
            { passive: true }
        );

        [
            "pointerup",
            "pointercancel",
            "pointerleave"
        ].forEach((eventName) => {
            row.addEventListener(
                eventName,
                cancelLongPress
            );
        });
    }

    async function handleChatAction(action) {
        const peerId = Number(
            contextPeerId || chat.peerId
        );

        if (!validId(peerId)) {
            return;
        }

        closeMenus();

        switch (action) {
            case "profile":
                await Z.openProfile(peerId);

                break;

            case "pin":
                await togglePinnedChat(
                    peerId
                );

                break;

            case "mute":
                await Z.toggleChatMute(
                    peerId
                );

                break;

            case "archive":
                await toggleArchivedChat(
                    peerId
                );

                break;

            case "alias":
                await Z.changeChatAlias(
                    peerId
                );

                break;

            case "search":
                if (
                    !sameId(
                        peerId,
                        chat.peerId
                    ) ||
                    !activeConversationVisible()
                ) {
                    await openConversation(
                        peerId
                    );
                }

                if (
                    sameId(
                        peerId,
                        chat.peerId
                    )
                ) {
                    openMessageSearch();
                }

                break;

            case "gallery":
                if (Z.media?.openGallery) {
                    await Z.media.openGallery(
                        peerId
                    );
                } else {
                    toast(
                        "Модуль галереи ещё не подключён."
                    );
                }

                break;

            case "theme":
                if (Z.themes?.open) {
                    await Z.themes.open(
                        "chat",
                        peerId
                    );
                } else {
                    toast(
                        "Редактор тем ещё не подключён."
                    );
                }

                break;

            case "block": {
                const result = await get(
                    `/api/profile/${peerId}`
                );

                const profile = result.profile;

                if (!profile) {
                    return;
                }

                await Z.changeBlock(
                    peerId,

                    !bool(
                        profile.blocked_by_me
                    ),

                    displayName(profile)
                );

                break;
            }
        }
    }

    function initConversationMenus() {
        listen(
            "chatMenuButton",
            "click",
            (event) => {
                event.preventDefault();

                if (!chat.peerId) {
                    return;
                }

                const menu = $("chatContextMenu");

                if (
                    menu &&
                    !menu.hidden &&
                    sameId(
                        contextPeerId,
                        chat.peerId
                    )
                ) {
                    closeMenus();

                    return;
                }

                showConversationMenu(
                    chat.peerId,
                    event.currentTarget
                );
            }
        );

        $$(
            "#chatContextMenu [data-chat-action]"
        ).forEach((button) => {
            button.addEventListener(
                "click",
                async (event) => {
                    event.preventDefault();

                    if (
                        button.dataset.busy === "1"
                    ) {
                        return;
                    }

                    Z.setBusy(button, true);

                    try {
                        await handleChatAction(
                            button.dataset.chatAction
                        );
                    } catch (error) {
                        reportError(error);
                    } finally {
                        Z.setBusy(button, false);
                    }
                }
            );
        });
    }

    Object.assign(Chat, {
        showMenu: showConversationMenu,
        handleAction: handleChatAction
    });

    // =========================================================
    // 17. CONVERSATION HEADER
    // =========================================================

    function renderConversationHeader() {
        const peer = chat.peer;

        if (!peer) {
            return;
        }

        const own = isOwnChat();

        const conversation =
            findConversation(peer.id);

        const displayPeer = {
            ...peer,

            alias:
                conversation?.alias ??
                peer.alias ??
                ""
        };

        text(
            "chatName",
            own
                ? "Сохранённые сообщения"
                : displayName(displayPeer)
        );

        renderAvatar(
            "chatAvatar",
            own
                ? state.profile || state.me
                : displayPeer,
            {
                saved: own,
                ring: true
            }
        );

        if (own) {
            text(
                "chatStatus",
                "Ваше личное облако"
            );

            if ($("chatStatus")) {
                $("chatStatus").style.color =
                    "var(--statusOff, #a69bbd)";
            }

            hide("typingIndicator");
        } else {
            renderPresence(
                "chatStatus",
                displayPeer
            );
        }

        chat.blockedByMe =
            bool(peer.blocked_by_me);

        chat.blocked =
            !own &&
            (
                chat.blockedByMe ||
                bool(peer.blocked_me)
            );

        updateComposerAvailability();

        const profileButton = $(
            "chatProfileButton"
        );

        if (profileButton) {
            profileButton.title = own
                ? "Сохранённые сообщения"
                : "Открыть профиль";

            profileButton.setAttribute(
                "aria-label",
                profileButton.title
            );
        }
    }

    function updateComposerAvailability() {
        const blocked = chat.blocked;

        visible(
            "blockedChatNotice",
            blocked
        );

        visible(
            "composer",
            !blocked
        );

        if (blocked) {
            const notice = $(
                "blockedChatNotice"
            );

            const message = chat.blockedByMe
                ? "Вы заблокировали этого пользователя."
                : "Отправка сообщений недоступна.";

            if (notice) {
                let label = notice.querySelector(
                    ".blocked-chat-text"
                );

                if (!label) {
                    label = create(
                        "span",
                        "blocked-chat-text"
                    );

                    notice.replaceChildren(
                        label
                    );
                }

                label.textContent = message;

                let unblockButton =
                    notice.querySelector(
                        ".unblock-chat-button"
                    );

                if (
                    chat.blockedByMe &&
                    !unblockButton
                ) {
                    unblockButton = create(
                        "button",
                        "secondary-button unblock-chat-button",
                        "Разблокировать"
                    );

                    unblockButton.type = "button";

                    unblockButton.addEventListener(
                        "click",
                        () => {
                            if (!chat.peerId) {
                                return;
                            }

                            Z.changeBlock(
                                chat.peerId,
                                false,
                                displayName(chat.peer)
                            ).catch(reportError);
                        }
                    );

                    notice.appendChild(
                        unblockButton
                    );
                }

                if (unblockButton) {
                    unblockButton.hidden =
                        !chat.blockedByMe;
                }
            }

            hide("typingIndicator");
        }

        [
            "messageInput",
            "attachmentButton",
            "emojiButton",
            "voiceButton",
            "circleButton",
            "sendButton",
            "sendGreeting"
        ].forEach((id) => {
            const element = $(id);

            if (element && blocked) {
                element.disabled = true;

                element.dataset.blockDisabled = "1";
            } else if (
                element?.dataset.blockDisabled === "1"
            ) {
                element.disabled = false;

                delete element.dataset.blockDisabled;
            }
        });

        if (!blocked) {
            updateComposerButtons();
        }
    }

    Object.assign(Chat, {
        renderHeader: renderConversationHeader,

        updateComposerAvailability
    });

    // =========================================================
    // 18. OPEN CONVERSATION
    // =========================================================

    function resetConversationSurface() {
        clear("messagesList");

        hide("emptyConversation");

        hide("pinnedBar");

        hide("messageSearchBar");

        hide("composerContext");

        hide("attachmentPreview");

        hide("typingIndicator");

        hide("scrollToBottom");

        hide("newMessagesCount");

        hide("loadOlderMessages");

        show("historyLoader");

        show("chatStatus");

        text("chatStatus", "");

        text("newMessagesCount", "");

        setValue("messageInput", "");

        setValue("messageSearchInput", "");

        chat.messages.clear();

        chat.messageElements.clear();

        chat.oldestId = null;
        chat.newestId = null;

        chat.historyHasMore = false;
        chat.historyLoading = false;

        chat.eventCursor = 0;
        chat.eventsLoading = false;

        chat.lastReadId = 0;

        chat.selectedMessageId = null;

        chat.replyTo = null;
        chat.editing = null;

        chat.pinnedMessage = null;

        chat.newMessages = 0;

        chat.typingActive = false;

        chat.draftRevision = 0;
        chat.draftDirty = false;
        chat.draftSaving = false;

        chat.searchResults = [];
        chat.searchIndex = -1;

        chat.messageSearchBefore = null;
        chat.messageSearchHasMore = false;

        chat.messageSearchGeneration += 1;

        chat.blocked = false;
        chat.blockedByMe = false;

        chat.scrollingToMessage = false;

        const input = $("messageInput");

        if (input) {
            input.style.height = "";
        }
    }

    function abortConversationRequests() {
        if (chat.conversationController) {
            chat.conversationController.abort();

            chat.conversationController = null;
        }

        clearTimeout(chat.eventTimer);

        clearTimeout(chat.readTimer);

        clearTimeout(chat.typingTimer);

        clearTimeout(chat.typingPollTimer);

        clearTimeout(chat.typingStopTimer);

        clearTimeout(chat.draftTimer);

        clearTimeout(chat.longPressTimer);

        chat.eventTimer = null;
        chat.readTimer = null;

        chat.typingTimer = null;
        chat.typingPollTimer = null;

        chat.typingStopTimer = null;

        chat.draftTimer = null;

        chat.longPressTimer = null;
    }

    async function openConversation(
        peerId,
        options = {}
    ) {
        const id = Number(peerId);

        if (
            !validId(id) ||
            !state.authenticated ||
            !chat.started
        ) {
            return;
        }

        const {
            preview = null,
            messageId = null,
            force = false
        } = options;

        closeMenus();

        if (
            sameId(chat.peerId, id) &&
            !force &&
            chat.peer &&
            chat.conversationController
        ) {
            showConversationSurface();

            if (messageId) {
                await jumpToMessage(
                    Number(messageId)
                );
            } else {
                scheduleRead();
            }

            return;
        }

        const previousPeerId = chat.peerId;

        const previousGeneration =
            chat.conversationGeneration;

        if (validId(previousPeerId)) {
            try {
                await flushDraft();

                if (
                    previousGeneration !==
                    chat.conversationGeneration
                ) {
                    return;
                }
            } catch (error) {
                if (error.name !== "AbortError") {
                    reportError(error);

                    return;
                }
            }

            stopTyping()
                .catch(() => {});
        }

        if (
            !chat.started ||
            !state.authenticated
        ) {
            return;
        }

        const generation =
            ++chat.conversationGeneration;

        abortConversationRequests();

        emit("chat:leaving", {
            peerId: previousPeerId
        });

        Z.media?.resetConversation?.();

        chat.conversationController =
            new AbortController();

        const signal =
            chat.conversationController.signal;

        resetConversationSurface();

        chat.peerId = id;

        const knownConversation =
            findConversation(id);

        const own = isOwnChat(id);

        chat.peer = own
            ? {
                ...state.profile,
                ...state.me,
                id
            }
            : {
                ...(knownConversation || {}),
                ...(preview || {}),
                id
            };

        state.activePeer = chat.peer;

        showConversationSurface();

        renderConversationHeader();

        setConversationLoading(true);

        if (Z.themes?.applyForChat) {
            Z.themes.applyForChat(id);
        }

        try {
            if (!own) {
                const result = await get(
                    `/api/profile/${id}`,
                    {
                        signal
                    }
                );

                if (
                    !conversationActive(
                        id,
                        generation
                    )
                ) {
                    return;
                }

                if (!result.profile) {
                    throw new Z.APIError(
                        "Пользователь не найден."
                    );
                }

                chat.peer = {
                    ...knownConversation,
                    ...result.profile,

                    alias:
                        knownConversation?.alias ||
                        preview?.alias ||
                        ""
                };
            } else {
                chat.peer = {
                    ...state.profile,
                    ...state.me,
                    id
                };
            }

            state.activePeer = chat.peer;

            renderConversationHeader();

            const results = await Promise.allSettled([
                loadInitialHistory(
                    id,
                    generation,
                    signal
                ),

                loadConversationDraft(
                    id,
                    generation,
                    signal
                ),

                loadPinnedMessage(
                    id,
                    generation,
                    signal
                )
            ]);

            if (
                !conversationActive(
                    id,
                    generation
                )
            ) {
                return;
            }

            if (results[0].status === "rejected") {
                throw results[0].reason;
            }

            for (const result of results.slice(1)) {
                if (
                    result.status === "rejected" &&
                    result.reason?.name !== "AbortError" &&
                    result.reason?.status !== 401
                ) {
                    console.warn(
                        "ZERO Chat: дополнительные данные не загружены.",
                        result.reason?.message
                    );
                }
            }

            setConversationLoading(false);

            startConversationEvents();

            startTypingPolling();

            if (messageId) {
                await jumpToMessage(
                    Number(messageId)
                );
            } else {
                scrollToBottom(false);
            }

            if (
                !conversationActive(
                    id,
                    generation
                )
            ) {
                return;
            }

            scheduleRead();

            updateComposerButtons();

            if (
                !isMobile() &&
                !chat.blocked &&
                !messageId &&
                !document.querySelector(
                    "dialog[open]"
                )
            ) {
                focusInput("messageInput");
            }

            emit("chat:opened", {
                peerId: id,

                peer: chat.peer,

                saved: own
            });
        } catch (error) {
            if (
                error.name === "AbortError" ||
                !conversationActive(
                    id,
                    generation
                )
            ) {
                return;
            }

            setConversationLoading(false);

            renderConversationError(
                id,
                error
            );
        }
    }

    function setConversationLoading(loading) {
        visible(
            "historyLoader",
            loading
        );

        const viewport = $("messagesViewport");

        if (viewport) {
            viewport.setAttribute(
                "aria-busy",
                String(loading)
            );
        }

        const composer = $("composer");

        if (composer) {
            composer.classList.toggle(
                "composer-loading",
                loading
            );

            composer.inert = loading;
        }

        if (loading) {
            hide("emptyConversation");
        }
    }

    function renderConversationError(
        peerId,
        error
    ) {
        const container = $("messagesList");

        if (!container) {
            reportError(error);

            return;
        }

        clear(container);

        const card = create(
            "div",
            "conversation-error"
        );

        card.style.margin = "30px auto";

        card.style.padding = "24px";

        card.style.maxWidth = "380px";

        card.style.textAlign = "center";

        card.style.borderRadius = "20px";

        card.style.background =
            "rgba(128, 100, 189, 0.12)";

        const title = create(
            "strong",
            "",
            "Не удалось загрузить чат"
        );

        const description = create(
            "p",
            "",
            getErrorMessage(error)
        );

        description.style.opacity = "0.75";

        description.style.margin =
            "12px 0 18px";

        const retry = create(
            "button",
            "primary-button",
            "Повторить"
        );

        retry.type = "button";

        retry.addEventListener(
            "click",
            () => {
                openConversation(
                    peerId,
                    {
                        force: true
                    }
                ).catch(reportError);
            }
        );

        card.append(
            title,
            description,
            retry
        );

        container.appendChild(card);

        hide("emptyConversation");

        hide("historyLoader");

        if ($("composer")) {
            $("composer").inert = true;
        }
    }

    Chat.open = openConversation;

    // =========================================================
    // 19. MOBILE AND DESKTOP NAVIGATION
    // =========================================================

    function showConversationSurface() {
        hide("welcomeScreen");

        show("conversation");

        const app = $("appScreen");

        if (app) {
            app.classList.add("chat-open");
        }

        updateConversationSelection();

        if (
            animationEnabled("screen_transitions") &&
            isMobile()
        ) {
            const conversation = $("conversation");

            if (conversation?.animate) {
                conversation.animate(
                    [
                        {
                            opacity: 0.75,

                            transform:
                                "translateX(22px)"
                        },
                        {
                            opacity: 1,

                            transform:
                                "translateX(0)"
                        }
                    ],
                    {
                        duration: 220,

                        easing:
                            "cubic-bezier(.22,.8,.3,1)"
                    }
                );
            }
        }
    }

    function backToSidebar() {
        closeMenus();

        if (chat.peerId) {
            flushDraft()
                .catch(reportError);

            stopTyping()
                .catch(() => {});
        }

        $("messageInput")?.blur();

        const app = $("appScreen");

        if (app) {
            app.classList.remove(
                "chat-open"
            );
        }

        updateConversationSelection();

        emit("chat:back", {
            peerId: chat.peerId
        });
    }

    function closeConversation() {
        const previousPeer = chat.peerId;

        chat.conversationGeneration += 1;

        abortConversationRequests();

        stopTyping()
            .catch(() => {});

        Z.media?.resetConversation?.();

        chat.peerId = null;
        chat.peer = null;

        state.activePeer = null;

        resetConversationSurface();

        hide("conversation");

        hide("historyLoader");

        show("welcomeScreen");

        $("appScreen")?.classList.remove(
            "chat-open"
        );

        updateConversationSelection();

        Z.themes?.applyForChat?.(null);

        emit("chat:closed", {
            peerId: previousPeer
        });
    }

    function initConversationNavigation() {
        listen(
            "chatBackButton",
            "click",
            backToSidebar
        );

        listen(
            "chatProfileButton",
            "click",
            () => {
                if (!chat.peerId) {
                    return;
                }

                if (isOwnChat()) {
                    Z.openProfile(
                        state.me.id
                    ).catch(reportError);

                    return;
                }

                Z.openProfile(
                    chat.peerId
                ).catch(reportError);
            }
        );

        listen(
            "chatGalleryButton",
            "click",
            () => {
                if (!chat.peerId) {
                    return;
                }

                if (Z.media?.openGallery) {
                    Promise.resolve(
                        Z.media.openGallery(
                            chat.peerId
                        )
                    ).catch(reportError);
                } else {
                    toast(
                        "Модуль медиа ещё не подключён."
                    );
                }
            }
        );

        listen(
            "chatSearchButton",
            "click",
            () => {
                if (chat.peerId) {
                    openMessageSearch();
                }
            }
        );

        on(
            "viewport:change",
            () => {
                updateConversationSelection();
            }
        );

        on(
            "profile:updated",
            ({ profile }) => {
                if (
                    !chat.started ||
                    !profile
                ) {
                    return;
                }

                if (isOwnChat()) {
                    chat.peer = {
                        ...chat.peer,
                        ...profile
                    };

                    state.activePeer = chat.peer;

                    renderConversationHeader();
                }

                renderConversationList();
            }
        );

        on(
            "chat:settings",
            ({ peerId, settings }) => {
                if (
                    !chat.started ||
                    !settings
                ) {
                    return;
                }

                const item =
                    findConversation(peerId);

                if (item) {
                    Object.assign(
                        item,
                        settings
                    );
                }

                if (
                    sameId(
                        chat.peerId,
                        peerId
                    ) &&
                    chat.peer
                ) {
                    Object.assign(
                        chat.peer,
                        settings
                    );

                    renderConversationHeader();
                }

                renderConversationList();
            }
        );

        on(
            "block:updated",
            ({ peerId, blocked }) => {
                if (!chat.started) {
                    return;
                }

                const item =
                    findConversation(peerId);

                if (item) {
                    item.blocked_by_me =
                        blocked;
                }

                if (
                    sameId(
                        peerId,
                        chat.peerId
                    ) &&
                    chat.peer
                ) {
                    chat.peer.blocked_by_me =
                        blocked;

                    if (blocked) {
                        stopTyping()
                            .catch(() => {});

                        Z.media
                            ?.resetConversation?.();
                    }

                    renderConversationHeader();
                }

                renderConversationList();
            }
        );
    }

    Object.assign(Chat, {
        back: backToSidebar,

        close: closeConversation,

        showConversationSurface,

        setConversationLoading
    });

    // =========================================================
    // END OF CHAT.JS — PART 1 OF 4
    // PART 2 CONTINUES DIRECTLY BELOW
    // =========================================================
      // =========================================================
    // 20. MESSAGE STORAGE AND RENDERING
    // =========================================================

    const pending = chat.pendingMessages;

    const fallbackReactions = [
        "❤️", "👍", "👎", "🔥", "😂", "🥰", "👏", "😁",
        "🤔", "🤯", "😱", "😢", "🎉", "🤩", "🤮", "💩",
        "🙏", "👌", "🕊", "🤡", "🥱", "😍", "💜", "💔",
        "⚡", "🍓", "🏆", "😘", "😎", "👀", "😴", "😭",
        "🤓", "😇", "🤝", "🤗", "🫡", "😡", "💯", "✨"
    ];

    const emojiGroups = {
        "Смайлы": Array.from(
            "😀😃😄😁😆😅😂🤣😊😇🙂🙃😉😌😍🥰😘😋😛😜🤪🤨🧐🤓😎🤩🥳😏😒😞😔😟😕🙁😣😖😫😩🥺😢😭😤😠😡🤬🤯😳🥵🥶😱😨😰😥🤗🤔🫣🤭🫢🤫🫡😶😐😑😬🙄😯😲🥱😴🤤😪😵🤐🥴🤢🤮🤧😷🤒🤕"
        ),
        "Жесты": [
            "👍", "👎", "👏", "🙌", "🤝", "🙏", "👌",
            "✌️", "🤞", "🤟", "🤘", "🤙", "👋", "💪",
            "👊", "✊", "🫶", "🫰", "☝️", "👆", "👇",
            "👈", "👉", "✍️", "👀", "🫵"
        ],
        "Сердца": [
            "❤️", "🧡", "💛", "💚", "💙", "💜", "🖤",
            "🤍", "🤎", "🩷", "🩵", "🩶", "💔", "💕",
            "💞", "💓", "💗", "💖", "💘", "💝", "💟",
            "🔥", "✨", "⭐", "💫", "⚡", "💯"
        ],
        "Природа": Array.from(
            "🐶🐱🐭🐹🐰🦊🐻🐼🐨🐯🦁🐮🐷🐸🐵🐔🐧🐦🦆🦅🦉🦇🐺🐗🐴🦋🐝🐞🐢🐍🦎🐙🐬🐳🌲🌳🌴🌵🌷🌹🌻🌸🌺🍀🌍🌙🌞🌈"
        ),
        "Еда": Array.from(
            "🍎🍐🍊🍋🍌🍉🍇🍓🫐🍈🍒🍑🥭🍍🥝🍅🥑🥦🥕🌽🥔🍞🥐🥨🧀🍔🍟🍕🌭🌮🌯🍜🍣🍰🍦🍫🍿🍩🍪🥤"
        ),
        "Разное": [
            "🎉", "🎁", "🎈", "🎊", "🎮", "🎧", "🎵",
            "🎶", "📷", "📱", "💻", "🚀", "🚗", "✈️",
            "🏠", "🏆", "⚽", "🏀", "💎", "🔒", "🔑",
            "✅", "❌", "❗", "❓", "💡", "📌", "📎"
        ]
    };

    const messageLocks = new Set();

    let renderScheduled = false;
    let draftRequest = Promise.resolve();
    let draftChange = 0;
    let draftConflict = false;
    let historyReady = false;
    let typingSentAt = 0;
    let typingVisible = false;
    let emojiCategory = "Смайлы";
    let favoriteGeneration = 0;
    let readInProgress = false;
    let greetingLoading = false;

    function messageIdOf(message) {
        return message?.client_id &&
            (message.pending || message.failed)
            ? `local-${message.client_id}`
            : Number(message?.id);
    }

    function ownMessage(message) {
        return sameId(
            message?.sender_id,
            state.me?.id
        );
    }

    function peerOfMessage(message) {
        return ownMessage(message)
            ? Number(message.receiver_id)
            : Number(message.sender_id);
    }

    function messageBelongsHere(message) {
        return sameId(
            peerOfMessage(message),
            chat.peerId
        );
    }

    function getMessage(id) {
        if (typeof id === "string" &&
            id.startsWith("local-")) {
            return pending.get(id.slice(6)) || null;
        }

        return chat.messages.get(Number(id)) || null;
    }

    function getAttachment(message) {
        return message?.attachment ||
            message?.attachments?.[0] ||
            null;
    }

    function messageAuthor(message) {
        if (ownMessage(message)) {
            return "Вы";
        }

        return displayName(
            chat.peer || {}
        );
    }

    function getSortedMessages() {
        const items = Array.from(
            chat.messages.values()
        ).sort(
            (a, b) => Number(a.id) - Number(b.id)
        );

        for (const item of pending.values()) {
            if (messageBelongsHere(item)) {
                items.push(item);
            }
        }

        return items;
    }

    function updateMessageBounds() {
        let oldest = null;
        let newest = null;

        for (const id of chat.messages.keys()) {
            if (!validId(id)) continue;

            if (oldest === null || id < oldest) {
                oldest = id;
            }

            if (newest === null || id > newest) {
                newest = id;
            }
        }

        chat.oldestId = oldest;
        chat.newestId = newest;
    }

    function storeMessages(messages) {
        if (!Array.isArray(messages)) return;

        for (const message of messages) {
            if (!validId(message.id)) continue;

            if (!messageBelongsHere(message)) {
                continue;
            }

            const id = Number(message.id);

            if (message.client_id && ownMessage(message)) {
                pending.delete(message.client_id);
            }

            chat.messages.set(id, {
                ...chat.messages.get(id),
                ...message,
                id
            });
        }

        updateMessageBounds();
    }

    function renderReceipt(element, message) {
        if (!element) return;

        element.replaceChildren();

        element.classList.remove(
            "read",
            "delivered",
            "sent",
            "pending",
            "failed"
        );

        element.style.color = "";

        if (!ownMessage(message) || isOwnChat()) {
            hide(element);
            return;
        }

        show(element);

        if (message.failed) {
            text(element, "!");
            element.title = "Ошибка отправки";
            element.classList.add("failed");
            element.style.color = "#ff829e";
        } else if (message.pending) {
            text(element, "◷");
            element.title = "Отправляется";
            element.classList.add("pending");
        } else if (message.read_at) {
            text(element, "✓✓");

            element.title =
                `Прочитано: ${formatDate(message.read_at, true)}`;

            element.classList.add("read");

            element.style.color =
                "var(--receiptRead, #c6a8ff)";
        } else if (message.delivered_at) {
            text(element, "✓✓");

            element.title =
                `Доставлено: ${formatDate(message.delivered_at, true)}`;

            element.classList.add("delivered");
        } else {
            text(element, "✓");
            element.title = "Отправлено";
            element.classList.add("sent");
        }
    }

    function renderMessageText(element, body) {
        if (!element) return;

        element.replaceChildren();

        if (!body) {
            hide(element);
            return;
        }

        show(element);

        const source = String(body);

        const pattern = /https?:\/\/[^\s<>"']+/gi;

        let index = 0;

        for (const match of source.matchAll(pattern)) {
            element.appendChild(
                document.createTextNode(
                    source.slice(index, match.index)
                )
            );

            const address = match[0];

            const link = create(
                "a",
                "message-link",
                address
            );

            link.href = address;
            link.target = "_blank";
            link.rel = "noopener noreferrer nofollow";

            element.appendChild(link);

            index = match.index + address.length;
        }

        element.appendChild(
            document.createTextNode(source.slice(index))
        );
    }

    function renderReactions(container, message) {
        if (!container) return;

        clear(container);

        const reactions = Array.isArray(
            message.reactions
        ) ? message.reactions : [];

        visible(container, reactions.length > 0);

        for (const reaction of reactions) {
            const button = create(
                "button",
                "reaction-chip"
            );

            button.type = "button";

            button.classList.toggle(
                "mine",
                bool(reaction.mine)
            );

            const emoji = create(
                "span",
                "reaction-emoji",
                reaction.emoji
            );

            const count = create(
                "span",
                "reaction-count",
                reaction.count || 1
            );

            button.append(emoji, count);

            button.addEventListener("click", (event) => {
                event.stopPropagation();

                toggleReaction(
                    message.id,
                    reaction.emoji
                ).catch(reportError);
            });

            container.appendChild(button);
        }
    }

    function renderReplyPreview(element, message) {
        if (!element) return;

        const reply = message.reply ||
            chat.messages.get(Number(message.reply_to));

        if (!message.reply_to && !reply) {
            hide(element);
            return;
        }

        show(element);

        const author = element.querySelector(
            ".reply-author"
        );

        const content = element.querySelector(
            ".reply-text"
        );

        text(
            author,
            reply ? messageAuthor(reply) : "Ответ"
        );

        text(
            content,
            reply
                ? messagePreview(reply, 160) ||
                    "Вложение"
                : "Перейти к сообщению"
        );

        element.addEventListener("click", (event) => {
            event.preventDefault();
            event.stopPropagation();

            jumpToMessage(
                Number(message.reply_to || reply?.id)
            ).catch(reportError);
        });
    }

    function createMessageElement(
        message,
        animate = false
    ) {
        const row = cloneTemplate("messageTemplate");

        const key = messageIdOf(message);

        row.dataset.messageId = String(key);

        row.classList.toggle(
            "outgoing",
            ownMessage(message)
        );

        row.classList.toggle(
            "incoming",
            !ownMessage(message)
        );

        row.classList.toggle(
            "pending",
            Boolean(message.pending)
        );

        row.classList.toggle(
            "failed",
            Boolean(message.failed)
        );

        if (animate &&
            animationEnabled("message_appearance")) {
            row.classList.add("new-message");
        }

        const bubble = row.querySelector(
            ".message-bubble"
        );

        const attachment = getAttachment(message);

        const media = row.querySelector(
            ".message-media"
        );

        const forwarded = row.querySelector(
            ".forwarded-label"
        );

        if (forwarded) {
            visible(
                forwarded,
                Boolean(
                    message.is_forwarded ||
                    message.forwarded_from
                )
            );
        }

        renderMessageText(
            row.querySelector(".message-text"),
            message.body
        );

        renderReplyPreview(
            row.querySelector(".message-reply"),
            message
        );

        if (attachment && media) {
            show(media);

            bubble?.classList.add("has-media");

            if (Z.media?.renderAttachment) {
                Z.media.renderAttachment(
                    media,
                    attachment,
                    message
                );
            } else {
                text(
                    media,
                    attachmentLabel(
                        attachment.kind,
                        attachment.filename
                    ) || "Вложение"
                );
            }
        } else {
            hide(media);
        }

        const time = row.querySelector(
            ".message-time"
        );

        if (time) {
            text(time, formatTime(message.created_at));

            time.title = formatDate(
                message.created_at,
                true
            );
        }

        const edited = row.querySelector(
            ".message-edited"
        );

        visible(edited, Boolean(message.edited_at));

        if (edited && message.edited_at) {
            text(edited, "изм.");

            edited.title =
                `Изменено: ${formatDate(message.edited_at, true)}`;
        }

        const favorite = row.querySelector(
            ".message-favorite"
        );

        visible(favorite, bool(message.favorite));

        if (favorite && message.favorite) {
            text(favorite, "★");
        }

        renderReceipt(
            row.querySelector(".message-receipt"),
            message
        );

        renderReactions(
            row.querySelector(".message-reactions"),
            message
        );

        const retry = row.querySelector(
            ".message-retry"
        );

        visible(retry, Boolean(message.failed));

        if (retry) {
            retry.type = "button";

            retry.title =
                message.error || "Повторить отправку";

            retry.addEventListener("click", (event) => {
                event.stopPropagation();

                retryMessage(
                    message.client_id
                ).catch(reportError);
            });
        }

        if (validId(message.id)) {
            bindMessageMenu(row, message);
        }

        return row;
    }

    function dateSeparator(input) {
        return create(
            "div",
            "date-separator",
            dayLabel(input)
        );
    }

    function renderHistory(options = {}) {
        const container = $("messagesList");

        if (!container) return;

        const messages = getSortedMessages();

        const previousElements = chat.messageElements;

        const nextElements = new Map();

        const fragment =
            document.createDocumentFragment();

        let previousDate = "";
        let unreadAdded = false;

        for (const message of messages) {
            const key = messageIdOf(message);

            const currentDate = dayKey(
                message.created_at
            );

            if (currentDate !== previousDate) {
                fragment.appendChild(
                    dateSeparator(message.created_at)
                );

                previousDate = currentDate;
            }

            if (
                !unreadAdded &&
                options.firstUnread &&
                Number(message.id) ===
                    Number(options.firstUnread)
            ) {
                fragment.appendChild(
                    create(
                        "div",
                        "unread-divider",
                        "Непрочитанные сообщения"
                    )
                );

                unreadAdded = true;
            }

            let element = previousElements.get(key);

            if (
                !element ||
                options.force ||
                options.changed?.has(key)
            ) {
                if (element) {
                    Z.media?.releaseElement?.(element);
                }

                element = createMessageElement(
                    message,
                    options.animate?.has(key)
                );
            }

            nextElements.set(key, element);

            fragment.appendChild(element);
        }

        for (const [key, element] of previousElements) {
            if (!nextElements.has(key)) {
                Z.media?.releaseElement?.(element);
            }
        }

        chat.messageElements = nextElements;

        container.replaceChildren(fragment);

        visible(
            "emptyConversation",
            messages.length === 0 && historyReady
        );

        visible(
            "loadOlderMessages",
            chat.historyHasMore
        );
    }

    function refreshMessageElement(id) {
        const message = getMessage(id);

        if (!message) return;

        const key = messageIdOf(message);

        const previous =
            chat.messageElements.get(key);

        if (!previous?.isConnected) {
            renderHistory();
            return;
        }

        const next = createMessageElement(message);

        Z.media?.releaseElement?.(previous);

        previous.replaceWith(next);

        chat.messageElements.set(key, next);
    }

    function scheduleHistoryRender() {
        if (renderScheduled) return;

        renderScheduled = true;

        requestAnimationFrame(() => {
            renderScheduled = false;

            if (chat.started && chat.peerId) {
                renderHistory();
            }
        });
    }

    Object.assign(Chat, {
        getMessage,
        getAttachment,
        ownMessage,
        messageAuthor,
        storeMessages,
        renderHistory,
        refreshMessageElement
    });

    // =========================================================
    // 21. SCROLL AND HISTORY PAGINATION
    // =========================================================

    function nearBottom() {
        const viewport = $("messagesViewport");

        if (!viewport) return true;

        return (
            viewport.scrollHeight -
            viewport.scrollTop -
            viewport.clientHeight
        ) < CONFIG.SCROLL_THRESHOLD;
    }

    function updateScrollButton() {
        const bottom = nearBottom();

        visible(
            "scrollToBottom",
            !bottom && chat.messages.size > 0
        );

        if (bottom) {
            chat.newMessages = 0;

            hide("newMessagesCount");
        } else {
            text(
                "newMessagesCount",
                chat.newMessages > 99
                    ? "99+"
                    : chat.newMessages
            );

            visible(
                "newMessagesCount",
                chat.newMessages > 0
            );
        }
    }

    function scrollToBottom(smooth = true) {
        const viewport = $("messagesViewport");

        if (!viewport) return;

        viewport.scrollTo({
            top: viewport.scrollHeight,
            behavior:
                smooth &&
                animationEnabled("screen_transitions")
                    ? "smooth"
                    : "auto"
        });

        chat.newMessages = 0;

        hide("newMessagesCount");

        updateScrollButton();
    }

    function conversationSignal() {
        return chat.conversationController?.signal;
    }

    async function loadInitialHistory(
        peerId,
        generation,
        signal
    ) {
        historyReady = false;

        const result = await get(
            query(`/api/messages/${peerId}`, {
                limit: CONFIG.MESSAGE_LIMIT
            }),
            { signal }
        );

        if (!conversationActive(peerId, generation)) {
            return;
        }

        chat.messages.clear();

        storeMessages(result.messages || []);

        chat.historyHasMore = bool(result.has_more);

        chat.eventCursor = Number(result.cursor) || 0;

        historyReady = true;

        renderHistory({ force: true });

        requestAnimationFrame(() => {
            if (conversationActive(peerId, generation)) {
                scrollToBottom(false);
            }
        });
    }

    async function loadOlderMessages() {
        if (
            !chat.peerId ||
            chat.historyLoading ||
            !chat.historyHasMore ||
            !chat.oldestId
        ) {
            return false;
        }

        const peerId = chat.peerId;
        const generation = chat.conversationGeneration;

        const before = chat.oldestId;

        const viewport = $("messagesViewport");

        const previousHeight =
            viewport?.scrollHeight || 0;

        const previousTop =
            viewport?.scrollTop || 0;

        chat.historyLoading = true;

        show("historyLoader");

        try {
            const result = await get(
                query(`/api/messages/${peerId}`, {
                    before,
                    limit: CONFIG.MESSAGE_LIMIT
                }),
                { signal: conversationSignal() }
            );

            if (!conversationActive(peerId, generation)) {
                return false;
            }

            const items = result.messages || [];

            storeMessages(items);

            chat.historyHasMore =
                bool(result.has_more) &&
                items.length > 0 &&
                Number(chat.oldestId) < before;

            renderHistory();

            if (viewport) {
                viewport.scrollTop =
                    previousTop +
                    viewport.scrollHeight -
                    previousHeight;
            }

            return items.length > 0;
        } finally {
            if (conversationActive(peerId, generation)) {
                chat.historyLoading = false;

                hide("historyLoader");
            }
        }
    }

    async function jumpToMessage(messageId) {
        const id = Number(messageId);

        if (!validId(id) || !chat.peerId) return;

        const peerId = chat.peerId;
        const generation = chat.conversationGeneration;

        chat.scrollingToMessage = true;

        Z.globalLoading(true);

        try {
            while (
                !chat.messages.has(id) &&
                chat.historyHasMore &&
                chat.oldestId > id
            ) {
                if (
                    !conversationActive(peerId, generation)
                ) return;

                if (chat.historyLoading) {
                    await sleep(100);
                    continue;
                }

                const loaded = await loadOlderMessages();

                if (!loaded) break;
            }

            if (!conversationActive(peerId, generation)) {
                return;
            }

            const row = chat.messageElements.get(id);

            if (!row) {
                toast(
                    "Сообщение удалено, скрыто или недоступно."
                );

                return;
            }

            row.scrollIntoView({
                block: "center",
                behavior:
                    animationEnabled("screen_transitions")
                        ? "smooth"
                        : "auto"
            });

            row.classList.add("highlight");

            setTimeout(() => {
                row.classList.remove("highlight");
            }, 1800);
        } finally {
            if (conversationActive(peerId, generation)) {
                chat.scrollingToMessage = false;
            }

            Z.globalLoading(false);
        }
    }

    function initHistoryScroll() {
        listen(
            "loadOlderMessages",
            "click",
            () => loadOlderMessages().catch(reportError)
        );

        listen("scrollToBottom", "click", () => {
            scrollToBottom(true);
            scheduleRead();
        });

        listen("messagesViewport", "scroll", () => {
            const viewport = $("messagesViewport");

            if (!viewport || !historyReady) return;

            if (
                viewport.scrollTop <
                    CONFIG.HISTORY_THRESHOLD &&
                !chat.scrollingToMessage &&
                chat.historyHasMore
            ) {
                loadOlderMessages().catch(reportError);
            }

            updateScrollButton();

            if (nearBottom()) {
                scheduleRead();
            }
        }, { passive: true });
    }

    Object.assign(Chat, {
        nearBottom,
        scrollToBottom,
        jumpToMessage,
        loadOlderMessages
    });

    // =========================================================
    // 22. DELIVERY AND READ RECEIPTS
    // =========================================================

    function scheduleRead() {
        clearTimeout(chat.readTimer);

        chat.readTimer = setTimeout(() => {
            markConversationRead().catch((error) => {
                if (
                    error.name !== "AbortError" &&
                    error.status !== 401
                ) {
                    console.warn(
                        "ZERO: отметка прочтения отложена."
                    );
                }
            });
        }, 350);
    }

    async function markConversationRead() {
        if (
            !canReadConversation() ||
            !historyReady ||
            !nearBottom() ||
            readInProgress ||
            isOwnChat() ||
            !chat.newestId
        ) return;

        const peerId = chat.peerId;
        const generation = chat.conversationGeneration;

        const upTo = chat.newestId;

        if (upTo <= chat.lastReadId) return;

        readInProgress = true;

        try {
            await post(
                `/api/messages/${peerId}/read`,
                { up_to: upTo },
                { signal: conversationSignal() }
            );

            if (!conversationActive(peerId, generation)) {
                return;
            }

            chat.lastReadId = upTo;

            const item = findConversation(peerId);

            if (
                !item ||
                Number(item.last_id || 0) <= upTo
            ) {
                setConversationUnread(peerId, 0);
            }
        } finally {
            readInProgress = false;
        }
    }

    async function refreshReceipts() {
        if (!chat.peerId || !historyReady) return;

        const peerId = chat.peerId;
        const generation = chat.conversationGeneration;

        const result = await get(
            query(`/api/messages/${peerId}`, {
                limit: 100
            }),
            { signal: conversationSignal() }
        );

        if (!conversationActive(peerId, generation)) {
            return;
        }

        for (const item of result.messages || []) {
            const message = chat.messages.get(
                Number(item.id)
            );

            if (!message) continue;

            message.delivered_at = item.delivered_at;
            message.read_at = item.read_at;

            const row = chat.messageElements.get(
                Number(item.id)
            );

            if (row) {
                renderReceipt(
                    row.querySelector(".message-receipt"),
                    message
                );
            }
        }
    }

    Chat.scheduleRead = scheduleRead;

    // =========================================================
    // 23. COMPOSER
    // =========================================================

    function resizeComposer() {
        const input = $("messageInput");

        if (!input) return;

        input.style.height = "auto";

        const maximum = isMobile() ? 145 : 210;

        input.style.height =
            `${Math.min(input.scrollHeight, maximum)}px`;

        input.style.overflowY =
            input.scrollHeight > maximum
                ? "auto"
                : "hidden";
    }

    function updateComposerButtons() {
        const body = value("messageInput").trim();

        const attachment = Boolean(
            Z.media?.hasAttachment?.()
        );

        const recording = Boolean(
            Z.media?.isRecording?.()
        );

        const hasContent =
            Boolean(body) ||
            attachment ||
            Boolean(chat.editing);

        visible(
            "sendButton",
            hasContent && !recording
        );

        visible(
            "voiceButton",
            !hasContent && !recording
        );

        visible(
            "circleButton",
            !hasContent && !recording
        );

        if ($("sendButton")) {
            $("sendButton").disabled =
                chat.blocked ||
                !chat.peerId ||
                (!body && !attachment) ||
                Boolean(Z.media?.uploading?.());
        }

        if ($("attachmentButton")) {
            $("attachmentButton").disabled =
                chat.blocked ||
                Boolean(chat.editing);
        }

        resizeComposer();
    }

    function renderComposerContext() {
        const editing = chat.editing;
        const reply = chat.replyTo;

        visible(
            "composerContext",
            Boolean(editing || reply)
        );

        if (editing) {
            text(
                "composerContextTitle",
                "Редактирование"
            );

            text(
                "composerContextText",
                messagePreview(editing, 160)
            );
        } else if (reply) {
            text(
                "composerContextTitle",
                `Ответ: ${messageAuthor(reply)}`
            );

            text(
                "composerContextText",
                messagePreview(reply, 160) ||
                "Вложение"
            );
        }

        updateComposerButtons();
    }

    function cancelComposerContext() {
        if (chat.editing) {
            setValue(
                "messageInput",
                chat.editing.previousInput || ""
            );
        }

        chat.editing = null;
        chat.replyTo = null;

        renderComposerContext();
    }

    function startReply(message) {
        if (!message || chat.blocked) return;

        cancelComposerContext();

        chat.replyTo = message;

        renderComposerContext();

        focusInput("messageInput");
    }

    function startEditing(message) {
        if (!message || !ownMessage(message)) return;

        if (Z.media?.hasAttachment?.()) {
            toast("Сначала уберите выбранное вложение.");

            return;
        }

        const previousInput = chat.editing
            ? chat.editing.previousInput
            : value("messageInput");

        chat.replyTo = null;

        chat.editing = {
            ...message,
            previousInput
        };

        stopTyping().catch(() => {});

        clearTimeout(chat.draftTimer);

        setValue("messageInput", message.body || "");

        renderComposerContext();

        focusInput("messageInput");
    }

    async function saveEditedMessage() {
        const editing = chat.editing;

        if (!editing) return;

        const body = value("messageInput").trim();

        if (!body) {
            toast("Введите текст сообщения.");
            return;
        }

        const peerId = chat.peerId;

        const generation = chat.conversationGeneration;

        if (body === String(editing.body || "")) {
            cancelComposerContext();
            return;
        }

        const result = await patch(
            `/api/messages/${editing.id}`,
            { body }
        );

        if (!conversationActive(peerId, generation)) {
            return;
        }

        const message = getMessage(editing.id);

        if (message) {
            message.body = result.body ?? body;

            message.edited_at =
                result.edited_at || message.edited_at;

            refreshMessageElement(message.id);

            refreshReplyReferences(message.id);
        }

        if (chat.editing?.id === editing.id) {
            cancelComposerContext();
        }

        refreshConversations();

        toast("Сообщение изменено.", "success");
    }

    Chat.updateComposerButtons =
        updateComposerButtons;

    Chat.cancelComposerContext =
        cancelComposerContext;

    // =========================================================
    // 24. SENDING AND RETRY
    // =========================================================

    function localTimestamp() {
        return new Date().toISOString();
    }

    function acceptSentMessage(message) {
        if (!message) return;

        if (message.client_id) {
            pending.delete(message.client_id);
        }

        if (messageBelongsHere(message)) {
            storeMessages([message]);

            renderHistory({
                changed: new Set([Number(message.id)]),
                animate: new Set([Number(message.id)])
            });

            scrollToBottom(false);
        }

        refreshConversations();
    }

    async function submitPendingMessage(item) {
        const key = item.client_id;

        if (messageLocks.has(key)) return;

        const session = state.sessionGeneration;

        messageLocks.add(key);

        item.failed = false;
        item.pending = true;

        if (messageBelongsHere(item)) {
            renderHistory({
                changed: new Set([messageIdOf(item)])
            });
        }

        try {
            const result = await post(
                "/api/messages",
                {
                    receiver_id: Number(item.receiver_id),
                    body: item.body,
                    client_id: key,
                    reply_to: item.reply_to || null
                }
            );

            if (session !== state.sessionGeneration) {
                return;
            }

            if (!result.message?.id) {
                throw new Error(
                    "Сервер не подтвердил отправку."
                );
            }

            acceptSentMessage(result.message);
        } catch (error) {
            if (
                session !== state.sessionGeneration ||
                error.name === "AbortError" ||
                error.status === 401
            ) return;

            item.failed = true;
            item.pending = false;
            item.error = getErrorMessage(error);

            pending.set(key, item);

            if (messageBelongsHere(item)) {
                renderHistory({
                    changed: new Set([messageIdOf(item)])
                });
            }

            toast(item.error, "error");
        } finally {
            messageLocks.delete(key);
        }
    }

    async function sendText(body = null) {
        if (!chat.peerId || chat.blocked) return;

        const content = String(
            body ?? value("messageInput")
        ).trim();

        if (!content) return;

        if (
            Array.from(content).length >
            CONFIG.MAX_MESSAGE_LENGTH
        ) {
            toast(
                "Максимальная длина — 2000 символов.",
                "error"
            );

            return;
        }

        const peerId = chat.peerId;

        const reply = chat.replyTo;

        const item = {
            id: null,
            client_id: clientId(),
            sender_id: Number(state.me.id),
            receiver_id: peerId,
            body: content,
            created_at: localTimestamp(),
            reply_to: reply?.id || null,
            reply: reply || null,
            reactions: [],
            pending: true,
            failed: false
        };

        pending.set(item.client_id, item);

        if (body === null) {
            setValue("messageInput", "");

            chat.replyTo = null;

            clearTimeout(chat.draftTimer);

            draftChange += 1;
            chat.draftDirty = false;

            renderComposerContext();

            stopTyping().catch(() => {});
        }

        renderHistory({
            animate: new Set([messageIdOf(item)])
        });

        scrollToBottom(false);

        await submitPendingMessage(item);

        if (
            sameId(peerId, chat.peerId) &&
            !item.failed &&
            !value("messageInput")
        ) {
            synchronizeDraftRevision(peerId)
                .catch(() => {});
        }
    }

    async function retryMessage(id) {
        const item = pending.get(id);

        if (!item || item.pending) return;

        await submitPendingMessage(item);
    }

    async function handleSend(event) {
        event?.preventDefault();

        if (
            chat.sending ||
            chat.blocked ||
            !chat.peerId ||
            !historyReady
        ) return;

        if (chat.editing) {
            chat.sending = true;

            try {
                await saveEditedMessage();
            } finally {
                chat.sending = false;
            }

            return;
        }

        if (Z.media?.hasAttachment?.()) {
            if (chat.replyTo) {
                toast(
                    "Ответы с вложениями требуют обновления серверного обработчика.",
                    "info"
                );

                return;
            }

            await Z.media.sendSelected();

            return;
        }

        await sendText();
    }

    function initComposer() {
        const composer = $("composer");

        if (composer?.tagName === "FORM") {
            listen(composer, "submit", (event) => {
                handleSend(event).catch(reportError);
            });
        }

        listen("sendButton", "click", (event) => {
            event.preventDefault();

            handleSend(event).catch(reportError);
        });

        listen("messageInput", "input", () => {
            updateComposerButtons();

            if (chat.editing) return;

            onDraftChanged();

            updateTyping();
        });

        listen("messageInput", "keydown", (event) => {
            if (event.isComposing) return;

            if (
                event.key === "Enter" &&
                !event.shiftKey &&
                !isMobile()
            ) {
                event.preventDefault();

                handleSend(event).catch(reportError);
            }

            if (event.key === "Escape") {
                cancelComposerContext();
            }

            if (
                event.key === "ArrowUp" &&
                !value("messageInput") &&
                !chat.editing
            ) {
                const last = Array.from(
                    chat.messages.values()
                ).reverse().find(
                    (message) =>
                        ownMessage(message) &&
                        message.body
                );

                if (last) {
                    event.preventDefault();

                    startEditing(last);
                }
            }
        });

        listen("cancelComposerContext", "click", () => {
            cancelComposerContext();
        });

        listen("composerContextText", "click", () => {
            const id = chat.replyTo?.id ||
                chat.editing?.id;

            if (id) {
                jumpToMessage(id).catch(reportError);
            }
        });

        listen("sendGreeting", "click", async () => {
            if (greetingLoading) return;

            greetingLoading = true;

            try {
                await sendText("Привет! 👋");
            } catch (error) {
                reportError(error);
            } finally {
                greetingLoading = false;
            }
        });
    }

    Object.assign(Chat, {
        sendText,
        acceptSentMessage,
        retryMessage,
        startReply,
        startEditing
    });

    // =========================================================
    // 25. MESSAGE CONTEXT MENU
    // =========================================================

    function selectedMessage() {
        return getMessage(chat.selectedMessageId);
    }

    function menuActionButton(action) {
        return $("messageContextMenu")
            ?.querySelector(
                `[data-message-action="${action}"]`
            );
    }

    function setActionText(action, title) {
        const button = menuActionButton(action);

        if (!button) return;

        const label = button.querySelector(
            ".menu-label, .label, [data-label]"
        );

        text(label || button, title);
    }

    function openMessageMenu(message, x, y) {
        if (!validId(message?.id)) return;

        chat.selectedMessageId = Number(message.id);

        const mine = ownMessage(message);
        const attachment = getAttachment(message);

        visible(
            menuActionButton("edit"),
            mine && Boolean(message.body)
        );

        visible(
            menuActionButton("delete"),
            mine
        );

        visible(
            menuActionButton("copy"),
            Boolean(message.body)
        );

        visible(
            menuActionButton("download"),
            Boolean(attachment)
        );

        visible(
            menuActionButton("reply"),
            !chat.blocked
        );

        setActionText(
            "favorite",
            message.favorite
                ? "Убрать из избранного"
                : "В избранное"
        );

        setActionText(
            "pin",
            sameId(
                chat.pinnedMessage?.id,
                message.id
            )
                ? "Открепить сообщение"
                : "Закрепить сообщение"
        );

        positionPopup(
            "messageContextMenu",
            x,
            y
        );
    }

    function bindMessageMenu(row, message) {
        let timer = null;
        let startX = 0;
        let startY = 0;
        let longPressed = false;

        const cancel = () => {
            clearTimeout(timer);
        };

        row.addEventListener("contextmenu", (event) => {
            if (
                event.target.closest(
                    "a, audio, video, input"
                )
            ) return;

            event.preventDefault();

            cancel();

            openMessageMenu(
                message,
                event.clientX,
                event.clientY
            );
        });

        row.addEventListener("pointerdown", (event) => {
            if (
                event.pointerType !== "touch" ||
                event.target.closest(
                    "button, a, input, audio, video"
                )
            ) return;

            startX = event.clientX;
            startY = event.clientY;

            longPressed = false;

            cancel();

            timer = setTimeout(() => {
                if (!row.isConnected) return;

                longPressed = true;

                openMessageMenu(
                    message,
                    startX,
                    startY
                );

                navigator.vibrate?.(18);
            }, CONFIG.LONG_PRESS_DELAY);
        }, { passive: true });

        row.addEventListener("pointermove", (event) => {
            if (
                Math.abs(event.clientX - startX) > 10 ||
                Math.abs(event.clientY - startY) > 10
            ) {
                cancel();
            }
        }, { passive: true });

        ["pointerup", "pointercancel", "pointerleave"]
            .forEach((name) => {
                row.addEventListener(name, cancel);
            });

        row.addEventListener("click", (event) => {
            if (longPressed) {
                event.preventDefault();
                event.stopPropagation();

                longPressed = false;
            }
        }, true);

        row.addEventListener("dblclick", (event) => {
            if (
                event.target.closest(
                    "button, a, input, video, audio"
                )
            ) return;

            if (window.getSelection()?.toString()) {
                return;
            }

            toggleReaction(
                message.id,
                "❤️"
            ).catch(reportError);
        });
    }

    async function handleMessageAction(action) {
        const message = selectedMessage();

        if (!message) return;

        closeMenus();

        switch (action) {
            case "reply":
                startReply(message);
                break;

            case "copy":
                await Z.copyText(message.body);
                break;

            case "edit":
                startEditing(message);
                break;

            case "favorite":
                await toggleFavorite(message);
                break;

            case "pin":
                await togglePinnedMessage(message);
                break;

            case "download":
                await Z.media?.download?.(
                    getAttachment(message)
                );
                break;

            case "info":
                showMessageInfo(message);
                break;

            case "hide":
                await removeMessage(message, false);
                break;

            case "delete":
                await removeMessage(message, true);
                break;
        }
    }

    function initMessageMenus() {
        $$(
            "#messageContextMenu [data-message-action]"
        ).forEach((button) => {
            button.addEventListener("click", () => {
                handleMessageAction(
                    button.dataset.messageAction
                ).catch(reportError);
            });
        });
    }

    // =========================================================
    // 26. REACTIONS
    // =========================================================

    async function loadReactions() {
        try {
            const result = await get("/api/reactions");

            chat.reactions = Array.isArray(
                result.reactions
            ) && result.reactions.length
                ? result.reactions
                : fallbackReactions;
        } catch {
            chat.reactions = fallbackReactions;
        }

        const container = $("reactionGrid");

        if (!container) return;

        clear(container);

        for (const emoji of chat.reactions) {
            const button = create(
                "button",
                "reaction-option",
                emoji
            );

            button.type = "button";

            button.addEventListener("click", () => {
                const message = selectedMessage();

                closeMenus();

                if (message) {
                    toggleReaction(
                        message.id,
                        emoji
                    ).catch(reportError);
                }
            });

            container.appendChild(button);
        }
    }

    async function toggleReaction(id, emoji) {
        const message = getMessage(id);

        if (!message || !emoji) return;

        const key = `reaction-${id}`;

        if (messageLocks.has(key)) return;

        messageLocks.add(key);

        try {
            const existing = message.reactions?.find(
                (item) =>
                    item.emoji === emoji &&
                    bool(item.mine)
            );

            const result = existing
                ? await del(`/api/messages/${id}/reaction`)
                : await put(
                    `/api/messages/${id}/reaction`,
                    { emoji }
                );

            message.reactions = result.reactions || [];

            if (messageBelongsHere(message)) {
                const row = chat.messageElements.get(
                    Number(id)
                );

                renderReactions(
                    row?.querySelector(
                        ".message-reactions"
                    ),
                    message
                );
            }
        } finally {
            messageLocks.delete(key);
        }
    }

    function initReactions() {
        $$(
            "#quickReactions [data-reaction]"
        ).forEach((button) => {
            button.addEventListener("click", () => {
                const message = selectedMessage();

                const emoji =
                    button.dataset.reaction ||
                    button.textContent.trim();

                closeMenus();

                if (message) {
                    toggleReaction(
                        message.id,
                        emoji
                    ).catch(reportError);
                }
            });
        });

        listen("moreReactions", "click", (event) => {
            event.preventDefault();

            const bounds = event.currentTarget
                .getBoundingClientRect();

            positionPopup(
                "reactionPicker",
                bounds.left,
                bounds.top
            );
        });
    }

    Chat.toggleReaction = toggleReaction;

    // =========================================================
    // 27. FAVORITES
    // =========================================================

    async function toggleFavorite(message) {
        const id = Number(message.id);

        const favorite = !bool(message.favorite);

        if (favorite) {
            await put(`/api/messages/${id}/favorite`);
        } else {
            await del(`/api/messages/${id}/favorite`);
        }

        message.favorite = favorite;

        const existing = getMessage(id);

        if (existing) {
            existing.favorite = favorite;

            refreshMessageElement(id);
        }

        if (!favorite) {
            chat.favorites = chat.favorites.filter(
                (item) => !sameId(item.id, id)
            );

            if ($("favoritesDialog")?.open) {
                renderFavorites();
            }
        }

        toast(
            favorite
                ? "Добавлено в избранное."
                : "Удалено из избранного.",
            "success"
        );
    }

    function renderFavorites() {
        const container = $("favoritesList");

        if (!container) return;

        clear(container);

        visible(
            "favoritesEmpty",
            chat.favorites.length === 0
        );

        visible(
            "favoritesLoadMore",
            chat.favoritesHasMore
        );

        for (const message of chat.favorites) {
            const peerId = peerOfMessage(message);

            const peer = findConversation(peerId);

            const card = create(
                "div",
                "favorite-item list-card"
            );

            const content = create(
                "button",
                "list-card-content"
            );

            content.type = "button";

            const title = create(
                "div",
                "list-card-title",
                isOwnChat(peerId)
                    ? "Сохранённые сообщения"
                    : peer
                        ? displayName(peer)
                        : `Диалог №${peerId}`
            );

            const preview = create(
                "div",
                "list-card-text",
                messagePreview(message, 160)
            );

            const date = create(
                "small",
                "",
                formatDate(message.created_at, true)
            );

            content.append(title, preview, date);

            content.addEventListener("click", () => {
                Z.closeAllDialogs();

                openConversation(peerId, {
                    messageId: message.id
                }).catch(reportError);
            });

            const remove = create(
                "button",
                "icon-button",
                "★"
            );

            remove.type = "button";
            remove.title = "Убрать из избранного";

            remove.style.color = "#ffd582";

            remove.addEventListener("click", () => {
                toggleFavorite({
                    ...message,
                    favorite: true
                }).catch(reportError);
            });

            card.append(content, remove);

            container.appendChild(card);
        }
    }

    async function loadFavorites(append = false) {
        if (chat.favoritesLoading) return;

        const generation = favoriteGeneration;

        chat.favoritesLoading = true;

        try {
            const result = await get(
                query("/api/favorites", {
                    before: append
                        ? chat.favoritesBefore
                        : null,

                    limit: CONFIG.FAVORITES_LIMIT
                })
            );

            if (generation !== favoriteGeneration) return;

            const messages = result.messages || [];

            chat.favorites = append
                ? [...chat.favorites, ...messages]
                : messages;

            chat.favoritesBefore =
                result.next_before ??
                messages.at(-1)?.id ??
                null;

            chat.favoritesHasMore =
                bool(result.has_more) &&
                Boolean(chat.favoritesBefore);

            renderFavorites();
        } finally {
            if (generation === favoriteGeneration) {
                chat.favoritesLoading = false;
            }
        }
    }

    async function openFavorites() {
        favoriteGeneration += 1;

        chat.favoritesLoading = false;
        chat.favorites = [];

        clear("favoritesList");

        hide("favoritesEmpty");
        hide("favoritesLoadMore");

        openDialog("favoritesDialog");

        await loadFavorites(false);
    }

    Chat.favorites = openFavorites;

    // =========================================================
    // 28. PINNED MESSAGES
    // =========================================================

    function renderPinnedMessage() {
        const message = chat.pinnedMessage;

        visible("pinnedBar", Boolean(message));

        if (!message) return;

        text(
            "pinnedText",
            messagePreview(message, 150) ||
            "Закреплённое сообщение"
        );
    }

    async function loadPinnedMessage(
        peerId = chat.peerId,
        generation = chat.conversationGeneration,
        signal = conversationSignal()
    ) {
        const result = await get(
            `/api/chats/${peerId}/pin`,
            { signal }
        );

        if (!conversationActive(peerId, generation)) {
            return;
        }

        chat.pinnedMessage = result.message || null;

        renderPinnedMessage();
    }

    async function togglePinnedMessage(message) {
        const peerId = chat.peerId;

        if (!peerId) return;

        if (sameId(chat.pinnedMessage?.id, message.id)) {
            await del(`/api/chats/${peerId}/pin`);

            if (!sameId(peerId, chat.peerId)) return;

            chat.pinnedMessage = null;
        } else {
            await put(`/api/chats/${peerId}/pin`, {
                message_id: Number(message.id)
            });

            if (!sameId(peerId, chat.peerId)) return;

            chat.pinnedMessage = message;
        }

        renderPinnedMessage();

        toast(
            chat.pinnedMessage
                ? "Сообщение закреплено."
                : "Сообщение откреплено.",
            "success"
        );
    }

    function initPinnedMessages() {
        listen("openPinnedMessage", "click", () => {
            if (chat.pinnedMessage) {
                jumpToMessage(
                    chat.pinnedMessage.id
                ).catch(reportError);
            }
        });

        listen("unpinMessage", "click", () => {
            if (chat.pinnedMessage) {
                togglePinnedMessage(
                    chat.pinnedMessage
                ).catch(reportError);
            }
        });
    }

    // =========================================================
    // 29. DELETE, HIDE AND MESSAGE INFO
    // =========================================================

    function refreshReplyReferences(id) {
        const original = getMessage(id);

        for (const message of chat.messages.values()) {
            if (!sameId(message.reply_to, id)) continue;

            message.reply = original
                ? {
                    id: original.id,
                    sender_id: original.sender_id,
                    body: truncate(original.body, 180),
                    kind: getAttachment(original)?.kind
                }
                : null;

            refreshMessageElement(message.id);
        }

        if (sameId(chat.pinnedMessage?.id, id)) {
            chat.pinnedMessage = original;

            renderPinnedMessage();
        }
    }

    async function eraseLocalMessage(id, animate = true) {
        const key = Number(id);

        const row = chat.messageElements.get(key);

        const generation = chat.conversationGeneration;

        if (
            row &&
            animate &&
            animationEnabled("message_delete")
        ) {
            row.classList.add("deleting");

            await sleep(200);
        }

        if (generation !== chat.conversationGeneration) {
            return;
        }

        if (row) {
            Z.media?.releaseElement?.(row);

            row.remove();
        }

        chat.messages.delete(key);
        chat.messageElements.delete(key);

        if (sameId(chat.replyTo?.id, key) ||
            sameId(chat.editing?.id, key)) {
            cancelComposerContext();
        }

        updateMessageBounds();

        refreshReplyReferences(key);

        renderHistory();
    }

    async function removeMessage(message, forEveryone) {
        if (forEveryone && !ownMessage(message)) {
            return;
        }

        const accepted = await Z.confirm(
            forEveryone
                ? "Удалить сообщение у всех?"
                : "Скрыть сообщение?",

            forEveryone
                ? "Сообщение будет удалено у обоих участников."
                : "Сообщение исчезнет только у вас.",

            forEveryone ? "Удалить" : "Скрыть",

            true
        );

        if (!accepted) return;

        if (forEveryone) {
            await del(`/api/messages/${message.id}`);
        } else {
            await post(
                `/api/messages/${message.id}/hide`
            );
        }

        if (messageBelongsHere(message)) {
            await eraseLocalMessage(message.id);
        }

        refreshConversations();
    }

    function showMessageInfo(message) {
        const container = $("messageInfoContent");

        if (!container) return;

        clear(container);

        const info = [
            ["Отправитель", messageAuthor(message)],
            [
                "Отправлено",
                formatDate(message.created_at, true)
            ],
            [
                "Изменено",
                message.edited_at
                    ? formatDate(message.edited_at, true)
                    : null
            ],
            [
                "Доставлено",
                message.delivered_at
                    ? formatDate(message.delivered_at, true)
                    : null
            ],
            [
                "Прочитано",
                message.read_at
                    ? formatDate(message.read_at, true)
                    : null
            ],
            ["Номер сообщения", message.id]
        ];

        const attachment = getAttachment(message);

        if (attachment) {
            info.push(
                ["Файл", attachment.filename],
                ["Размер", Z.formatBytes(attachment.size)]
            );
        }

        for (const [label, content] of info) {
            if (content === null || content === undefined) {
                continue;
            }

            const row = create("div", "settings-row");

            row.append(
                create("span", "", label),
                create("strong", "", content)
            );

            container.appendChild(row);
        }

        openDialog("messageInfoDialog");
    }

    // =========================================================
    // 30. MESSAGE SEARCH
    // =========================================================

    function openMessageSearch() {
        show("messageSearchBar");

        focusInput("messageSearchInput");

        $("messageSearchInput")?.select();
    }

    function closeMessageSearch() {
        chat.messageSearchGeneration += 1;

        chat.searchResults = [];
        chat.searchIndex = -1;

        setValue("messageSearchInput", "");

        text("searchResultCount", "");

        hide("messageSearchBar");
    }

    function updateSearchResultCounter() {
        const total = chat.searchResults.length;

        text(
            "searchResultCount",
            total
                ? `${chat.searchIndex + 1} / ${total}${
                    chat.messageSearchHasMore ? "+" : ""
                }`
                : "0"
        );
    }

    async function runMessageSearch(append = false) {
        const search = value("messageSearchInput")
            .trim()
            .slice(0, 150);

        const peerId = chat.peerId;

        const generation = ++chat.messageSearchGeneration;

        if (!search || !peerId) {
            chat.searchResults = [];
            chat.searchIndex = -1;

            updateSearchResultCounter();

            return;
        }

        const result = await get(
            query(`/api/chats/${peerId}/search`, {
                q: search,
                limit: CONFIG.SEARCH_LIMIT,

                before: append
                    ? chat.messageSearchBefore
                    : null
            }),
            { signal: conversationSignal() }
        );

        if (
            generation !== chat.messageSearchGeneration ||
            !sameId(peerId, chat.peerId)
        ) return;

        const items = result.messages || [];

        chat.searchResults = append
            ? [...chat.searchResults, ...items]
            : items;

        chat.messageSearchBefore =
            result.next_before ?? null;

        chat.messageSearchHasMore =
            bool(result.has_more) &&
            Boolean(chat.messageSearchBefore);

        if (!append) {
            chat.searchIndex = items.length ? 0 : -1;
        }

        updateSearchResultCounter();

        if (!append && items.length) {
            await jumpToMessage(items[0].id);
        }
    }

    const debouncedMessageSearch = debounce(() => {
        runMessageSearch(false).catch(reportError);
    }, 350);

    async function moveSearchResult(direction) {
        if (!chat.searchResults.length) return;

        let index = chat.searchIndex + direction;

        if (
            index >= chat.searchResults.length &&
            chat.messageSearchHasMore
        ) {
            await runMessageSearch(true);
        }

        const total = chat.searchResults.length;

        if (!total) return;

        index = (index + total) % total;

        chat.searchIndex = index;

        updateSearchResultCounter();

        await jumpToMessage(
            chat.searchResults[index].id
        );
    }

    function initMessageSearch() {
        listen("messageSearchInput", "input", () => {
            chat.messageSearchGeneration += 1;

            debouncedMessageSearch();
        });

        listen("messageSearchInput", "keydown", (event) => {
            if (event.key === "Escape") {
                closeMessageSearch();
            }

            if (event.key === "Enter") {
                event.preventDefault();

                moveSearchResult(
                    event.shiftKey ? -1 : 1
                ).catch(reportError);
            }
        });

        listen("previousSearchResult", "click", () => {
            moveSearchResult(-1).catch(reportError);
        });

        listen("nextSearchResult", "click", () => {
            moveSearchResult(1).catch(reportError);
        });

        listen(
            "closeMessageSearch",
            "click",
            closeMessageSearch
        );
    }

    // =========================================================
    // 31. DRAFTS AND REVISION CONTROL
    // =========================================================

    function draftKey(peerId) {
        return `zero_draft_${state.me?.id}_${peerId}`;
    }

    function rememberLocalDraft(peerId, body) {
        if (!state.me?.id || !peerId) return;

        if (body) {
            Z.storage.saveJSON(
                draftKey(peerId),
                {
                    body,
                    revision: chat.draftRevision
                }
            );
        } else {
            Z.storage.remove(draftKey(peerId));
        }
    }

    async function loadConversationDraft(
        peerId,
        generation,
        signal
    ) {
        const initialChange = draftChange;

        const result = await get(
            `/api/chats/${peerId}/draft`,
            { signal }
        );

        if (!conversationActive(peerId, generation)) {
            return;
        }

        const draft = result.draft || {};

        const local = Z.storage.json(
            draftKey(peerId),
            null
        );

        chat.draftRevision = Number(draft.revision) || 0;

        draftConflict = false;

        if (
            initialChange !== draftChange ||
            chat.draftDirty ||
            chat.editing
        ) return;

        let body = draft.body || "";

        if (local?.body && local.body !== body) {
            if (Number(local.revision) === chat.draftRevision) {
                body = local.body;

                chat.draftDirty = true;
            } else {
                const restore = await Z.confirm(
                    "Обнаружен локальный черновик",
                    "Вернуть несохранённый текст с этого устройства вместо серверного черновика?",
                    "Вернуть"
                );

                if (!conversationActive(peerId, generation)) {
                    return;
                }

                if (restore) {
                    body = local.body;
                    chat.draftDirty = true;
                } else {
                    Z.storage.remove(draftKey(peerId));
                }
            }
        }

        setValue("messageInput", body);

        updateComposerButtons();

        if (chat.draftDirty) {
            onDraftChanged();
        }
    }

    function onDraftChanged() {
        if (!chat.peerId || chat.editing) return;

        draftChange += 1;

        chat.draftDirty = true;

        draftConflict = false;

        const body = value("messageInput");

        rememberLocalDraft(chat.peerId, body);

        const item = findConversation(chat.peerId);

        if (item) {
            item.draft = body;
        }

        clearTimeout(chat.draftTimer);

        chat.draftTimer = setTimeout(() => {
            flushDraft().catch((error) => {
                if (error.status !== 0) {
                    reportError(error);
                }
            });
        }, CONFIG.DRAFT_DELAY);
    }

    async function flushDraft() {
        clearTimeout(chat.draftTimer);

        if (
            !chat.peerId ||
            !chat.draftDirty ||
            chat.editing ||
            draftConflict
        ) return;

        const peerId = chat.peerId;

        const generation = chat.conversationGeneration;

        const session = state.sessionGeneration;

        const body = value("messageInput");

        const change = draftChange;

        const key = draftKey(peerId);

        rememberLocalDraft(peerId, body);

        const job = async () => {
            if (
                session !== state.sessionGeneration ||
                !conversationActive(peerId, generation)
            ) return;

            chat.draftSaving = true;

            try {
                const revision = chat.draftRevision;

                const result = body
                    ? await put(
                        `/api/chats/${peerId}/draft`,
                        { body, revision }
                    )
                    : await del(
                        `/api/chats/${peerId}/draft`,
                        { revision }
                    );

                if (!conversationActive(peerId, generation)) {
                    return;
                }

                chat.draftRevision = Number(
                    result.draft?.revision ??
                    result.revision ??
                    revision + 1
                );

                if (change === draftChange) {
                    chat.draftDirty = false;

                    Z.storage.remove(key);
                }

                const item = findConversation(peerId);

                if (item) {
                    item.draft = body;

                    item.draft_revision =
                        chat.draftRevision;
                }
            } catch (error) {
                if (error.status === 409) {
                    if (
                        !conversationActive(peerId, generation)
                    ) return;

                    const latest = error.data?.draft || {};

                    chat.draftRevision =
                        Number(latest.revision) || 0;

                    if ((latest.body || "") === body) {
                        chat.draftDirty = false;

                        Z.storage.remove(key);

                        return;
                    }

                    draftConflict = true;

                    const keep = await Z.confirm(
                        "Черновик изменён",
                        "На другом устройстве сохранён другой текст. Оставить ваш вариант?",
                        "Оставить мой"
                    );

                    if (
                        !conversationActive(peerId, generation)
                    ) return;

                    draftConflict = false;

                    if (keep) {
                        onDraftChanged();
                    } else {
                        setValue(
                            "messageInput",
                            latest.body || ""
                        );

                        chat.draftDirty = false;

                        Z.storage.remove(key);

                        updateComposerButtons();
                    }

                    return;
                }

                if (error.status === 0) {
                    return;
                }

                throw error;
            } finally {
                if (conversationActive(peerId, generation)) {
                    chat.draftSaving = false;
                }
            }
        };

        const request = draftRequest
            .catch(() => {})
            .then(job);

        draftRequest = request;

        return request;
    }

    async function synchronizeDraftRevision(peerId) {
        const generation = chat.conversationGeneration;

        if (!sameId(peerId, chat.peerId)) return;

        Z.storage.remove(draftKey(peerId));

        const result = await get(
            `/api/chats/${peerId}/draft`,
            { signal: conversationSignal() }
        );

        if (!conversationActive(peerId, generation)) {
            return;
        }

        const draft = result.draft || {};

        chat.draftRevision = Number(draft.revision) || 0;

        if (
            !chat.draftDirty &&
            !value("messageInput") &&
            draft.body &&
            !chat.editing
        ) {
            setValue("messageInput", draft.body);

            updateComposerButtons();
        }
    }

    Chat.flushDraft = flushDraft;

    // =========================================================
    // 32. TYPING INDICATOR
    // =========================================================

    async function stopTyping() {
        clearTimeout(chat.typingStopTimer);

        const peerId = chat.peerId;

        if (!peerId || !chat.typingActive) return;

        chat.typingActive = false;

        typingSentAt = 0;

        if (isOwnChat(peerId)) return;

        try {
            await del(`/api/chats/${peerId}/typing`);
        } catch {
            // Server expires the indicator automatically.
        }
    }

    function updateTyping() {
        if (
            !chat.peerId ||
            chat.blocked ||
            isOwnChat() ||
            chat.editing ||
            !bool(state.privacy?.privacy_typing, false)
        ) return;

        if (!value("messageInput").trim()) {
            stopTyping();

            return;
        }

        const now = Date.now();

        if (now - typingSentAt > CONFIG.TYPING_INTERVAL) {
            typingSentAt = now;

            chat.typingActive = true;

            post(
                `/api/chats/${chat.peerId}/typing`,
                { typing: true }
            ).catch(() => {});
        }

        clearTimeout(chat.typingStopTimer);

        chat.typingStopTimer = setTimeout(
            stopTyping,
            CONFIG.TYPING_STOP_DELAY
        );
    }

    function showTypingIndicator(active) {
        typingVisible = active;

        visible("typingIndicator", active);

        visible("chatStatus", !active);
    }

    function startTypingPolling() {
        clearTimeout(chat.typingPollTimer);

        const peerId = chat.peerId;

        const generation = chat.conversationGeneration;

        if (!peerId || isOwnChat()) return;

        async function poll() {
            if (!conversationActive(peerId, generation)) {
                return;
            }

            try {
                if (
                    !document.hidden &&
                    activeConversationVisible() &&
                    !chat.blocked
                ) {
                    const result = await get(
                        `/api/chats/${peerId}/typing`,
                        {
                            signal: conversationSignal(),
                            timeout: 10000
                        }
                    );

                    if (conversationActive(peerId, generation)) {
                        showTypingIndicator(
                            bool(result.typing)
                        );
                    }
                } else {
                    showTypingIndicator(false);
                }
            } catch {
                if (conversationActive(peerId, generation)) {
                    showTypingIndicator(false);
                }
            } finally {
                if (conversationActive(peerId, generation)) {
                    chat.typingPollTimer = setTimeout(
                        poll,
                        document.hidden ? 12000 : 2750
                    );
                }
            }
        }

        poll();
    }

    Chat.stopTyping = stopTyping;

    // =========================================================
    // 33. CHAT EVENTS SYNCHRONIZATION
    // =========================================================

    async function processEvents(result, peerId, generation) {
        if (!conversationActive(peerId, generation)) {
            return;
        }

        const events = result.events || [];

        const changed = new Set();
        const animated = new Set();

        const removed = new Set();

        let receipts = bool(result.refresh_receipts);
        let reloadPin = false;
        let reloadDraft = false;
        let reloadSettings = false;

        const atBottom = nearBottom();

        let newCount = 0;

        for (const event of events) {
            const id = Number(event.message_id);

            switch (event.event_type) {
                case "delete":
                case "hide":
                    if (validId(id)) {
                        removed.add(id);
                    }

                    break;

                case "read":
                case "delivery":
                    receipts = true;
                    break;

                case "read_local":
                    reloadSettings = true;
                    break;

                case "pin":
                case "unpin":
                    reloadPin = true;
                    break;

                case "draft":
                    reloadDraft = true;
                    break;

                case "settings":
                    reloadSettings = true;
                    break;
            }
        }

        for (const message of result.messages || []) {
            const id = Number(message.id);

            if (
                !validId(id) ||
                removed.has(id) ||
                !messageBelongsHere(message)
            ) continue;

            const exists = chat.messages.has(id);

            const isNew =
                !exists &&
                (!chat.newestId || id > chat.newestId);

            if (
                !exists &&
                chat.oldestId &&
                id < chat.oldestId
            ) {
                continue;
            }

            if (isNew && !ownMessage(message)) {
                newCount += 1;
            }

            if (isNew) {
                animated.add(id);
            }

            changed.add(id);

            storeMessages([message]);
        }

        for (const id of removed) {
            if (!chat.messages.has(id)) continue;

            await eraseLocalMessage(id, true);

            if (!conversationActive(peerId, generation)) {
                return;
            }
        }

        if (changed.size) {
            renderHistory({
                changed,
                animate: animated
            });

            for (const id of changed) {
                refreshReplyReferences(id);
            }

            if (atBottom && animated.size) {
                scrollToBottom(false);
            } else if (newCount) {
                chat.newMessages += newCount;

                updateScrollButton();
            }
        }

        if (receipts) {
            await refreshReceipts();
        }

        if (!conversationActive(peerId, generation)) return;

        if (reloadPin) {
            await loadPinnedMessage();
        }

        if (
            reloadDraft &&
            !chat.draftSaving &&
            !chat.draftDirty &&
            !chat.editing &&
            !draftConflict
        ) {
            await loadConversationDraft(
                peerId,
                generation,
                conversationSignal()
            );
        }

        if (!conversationActive(peerId, generation)) return;

        if (
            reloadSettings ||
            changed.size ||
            removed.size
        ) {
            refreshConversations();
        }

        if (nearBottom()) {
            scheduleRead();
        }
    }

    function startConversationEvents() {
        clearTimeout(chat.eventTimer);

        const peerId = chat.peerId;
        const generation = chat.conversationGeneration;

        if (!peerId) return;

        async function poll() {
            if (!conversationActive(peerId, generation)) {
                return;
            }

            let delay = document.hidden
                ? CONFIG.EVENT_BACKGROUND_INTERVAL
                : CONFIG.EVENT_INTERVAL;

            try {
                if (!navigator.onLine) {
                    delay = 8000;
                    return;
                }

                chat.eventsLoading = true;

                const result = await get(
                    query(`/api/chats/${peerId}/events`, {
                        after: chat.eventCursor
                    }),
                    {
                        signal: conversationSignal(),
                        timeout: 18000
                    }
                );

                if (!conversationActive(peerId, generation)) {
                    return;
                }

                await processEvents(
                    result,
                    peerId,
                    generation
                );

                if (!conversationActive(peerId, generation)) {
                    return;
                }

                const cursor = Number(result.cursor);

                if (Number.isFinite(cursor)) {
                    chat.eventCursor = Math.max(
                        chat.eventCursor,
                        cursor
                    );
                }

                if (result.has_more) {
                    delay = 180;
                }
            } catch (error) {
                if (error.status === 429) {
                    delay = Math.max(
                        10000,
                        Number(error.data?.retry_after || 15) *
                            1000
                    );
                } else {
                    delay = 7000;
                }
            } finally {
                if (conversationActive(peerId, generation)) {
                    chat.eventsLoading = false;

                    chat.eventTimer = setTimeout(
                        poll,
                        delay
                    );
                }
            }
        }

        poll();
    }

    // =========================================================
    // 34. EMOJI PICKER
    // =========================================================

    function insertEmoji(emoji) {
        const input = $("messageInput");

        if (!input || chat.blocked) return;

        const start = input.selectionStart ??
            input.value.length;

        const end = input.selectionEnd ?? start;

        const result =
            input.value.slice(0, start) +
            emoji +
            input.value.slice(end);

        if (result.length > CONFIG.MAX_MESSAGE_LENGTH) {
            return;
        }

        input.setRangeText(
            emoji,
            start,
            end,
            "end"
        );

        input.dispatchEvent(
            new Event("input", { bubbles: true })
        );

        input.focus({ preventScroll: true });
    }

    function renderEmojiGrid() {
        const grid = $("emojiGrid");

        if (!grid) return;

        clear(grid);

        const search = value("emojiSearch")
            .trim()
            .toLowerCase();

        let items = emojiGroups[emojiCategory] || [];

        if (search) {
            items = Object.entries(emojiGroups)
                .filter(([group, emojis]) =>
                    group.toLowerCase().includes(search) ||
                    emojis.some((item) => item.includes(search))
                )
                .flatMap(([, emojis]) => emojis);
        }

        for (const emoji of new Set(items)) {
            const button = create(
                "button",
                "emoji-item",
                emoji
            );

            button.type = "button";

            button.addEventListener("click", () => {
                insertEmoji(emoji);
            });

            grid.appendChild(button);
        }
    }

    function initEmojiPicker() {
        const categories = $("emojiCategories");

        if (categories) {
            clear(categories);

            for (const [name, emojis] of
                Object.entries(emojiGroups)) {
                const button = create(
                    "button",
                    "emoji-category",
                    emojis[0]
                );

                button.title = name;
                button.type = "button";

                button.addEventListener("click", () => {
                    emojiCategory = name;

                    setValue("emojiSearch", "");

                    renderEmojiGrid();
                });

                categories.appendChild(button);
            }
        }

        listen("emojiButton", "click", (event) => {
            event.preventDefault();

            renderEmojiGrid();

            togglePopup(
                "emojiPicker",
                event.currentTarget
            );
        });

        listen(
            "emojiSearch",
            "input",
            renderEmojiGrid
        );
    }

    // =========================================================
    // 35. LIFECYCLE
    // =========================================================

    function initChat() {
        if (chat.initialized) return;

        chat.initialized = true;

        initChatFilters();
        initGlobalSearch();

        initConversationMenus();
        initConversationNavigation();

        initHistoryScroll();
        initComposer();

        initMessageMenus();
        initReactions();

        initPinnedMessages();
        initMessageSearch();

        initEmojiPicker();

        listen("favoritesLoadMore", "click", () => {
            loadFavorites(true).catch(reportError);
        });

        on("notifications:received", () => {
            if (chat.started) {
                refreshConversations();
            }
        });

        on("app:visible", () => {
            if (!chat.started) return;

            refreshConversations();

            scheduleRead();
        });

        on("app:focus", scheduleRead);

        on("app:hidden", () => {
            flushDraft().catch(() => {});

            stopTyping();
        });

        on("connection:restored", () => {
            if (chat.draftDirty) {
                flushDraft().catch(reportError);
            }

            scheduleRead();
        });

        on("chat:leaving", () => {
            draftChange += 1;

            historyReady = false;

            typingVisible = false;

            closeMessageSearch();

            debouncedMessageSearch.cancel();
        });

        window.addEventListener("beforeunload", () => {
            if (
                chat.started &&
                chat.peerId &&
                chat.draftDirty &&
                !chat.editing
            ) {
                rememberLocalDraft(
                    chat.peerId,
                    value("messageInput")
                );
            }
        });
    }

    async function startChat() {
        if (chat.started) return;

        chat.started = true;

        chat.generation += 1;

        chat.section = "chats";
        chat.filter = "all";

        state.currentSection = "chats";

        historyReady = false;

        refreshSidebarTitle();

        Z.markNavigation("chats");

        setChatFilter("all");

        await Promise.allSettled([
            refreshConversations({ silent: false }),
            loadReactions()
        ]);

        if (chat.started) {
            scheduleConversationRefresh();
        }
    }

    function stopChat() {
        chat.started = false;

        chat.generation += 1;
        chat.conversationGeneration += 1;

        favoriteGeneration += 1;

        abortConversationRequests();

        cancelUserSearch();

        clearTimeout(chat.listTimer);

        debouncedMessageSearch.cancel();

        chat.listTimer = null;
        chat.listRequest = null;

        chat.listLoading = false;
        chat.listRefreshPending = false;

        chat.peerId = null;
        chat.peer = null;

        chat.messages.clear();
        chat.messageElements.clear();

        pending.clear();

        chat.favorites = [];

        chat.searchUsers = [];
        chat.searchResults = [];

        chat.replyTo = null;
        chat.editing = null;
        chat.pinnedMessage = null;

        chat.draftDirty = false;

        messageLocks.clear();

        historyReady = false;
        draftConflict = false;

        draftChange += 1;
        draftRequest = Promise.resolve();

        closeMenus();
    }

    Object.assign(Chat, {
        init: initChat,
        start: startChat,
        stop: stopChat
    });

})();
