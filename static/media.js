/*
 * ZERO Messenger
 * Version 0.20 — Aurora
 * Media engine
 */

(() => {
    "use strict";

    const Z = window.ZERO;

    if (!Z) return;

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
        get,
        query,
        toast,
        reportError,
        openDialog,
        closeDialog,
        formatBytes,
        formatDuration,
        cloneTemplate,
        clientId
    } = Z;

    const Media = Z.media = {};

    const MAX_SIZE = 25 * 1024 * 1024;

    const media = {
        initialized: false,
        started: false,

        selected: null,
        previewURL: null,
        selectedClientId: null,

        upload: null,

        recording: null,
        stream: null,
        chunks: [],
        recordingKind: null,

        startedAt: 0,
        pausedAt: 0,
        pausedDuration: 0,

        timer: null,

        facingMode: "user",

        circleFile: null,

        galleryPeerId: null,
        galleryKind: "all",
        galleryItems: [],
        galleryBefore: null,
        galleryMore: false,
        galleryLoading: false,

        viewerItems: [],
        viewerIndex: 0,

        generation: 0,
        galleryGeneration: 0,
        viewerGeneration: 0,
        captureGeneration: 0
    };

    Media.state = media;

    const elementResources = new Map();

    let activePlayer = null;
    let circleURL = null;
    let viewerURL = null;
    let recorderCancelled = false;
    let audioAnalyser = null;
    let waveformAnimation = null;

    // =========================================================
    // 01. FILE TYPES
    // =========================================================

    function getKind(attachment) {
        const name = String(
            attachment?.filename ||
            attachment?.name ||
            ""
        ).toLowerCase();

        const type = String(
            attachment?.mime ||
            attachment?.type ||
            ""
        ).toLowerCase();

        const kind = attachment?.kind || "";

        if (
            kind === "circle" ||
            (
                name.startsWith("circle-") &&
                (kind === "video" ||
                    type.startsWith("video/"))
            )
        ) return "circle";

        if (
            kind === "voice" ||
            (
                name.startsWith("voice-") &&
                (kind === "audio" ||
                    type.startsWith("audio/"))
            )
        ) return "voice";

        if (kind) return kind;

        if (type.startsWith("image/")) return "image";
        if (type.startsWith("video/")) return "video";
        if (type.startsWith("audio/")) return "audio";

        return "file";
    }

    function normalizeAttachment(item) {
        if (!item) return null;

        const source = item.attachment ||
            item.attachments?.[0] ||
            item;

        const id = Number(
            source.attachment_id ||
            source.id
        );

        if (!Number.isSafeInteger(id) || id <= 0) {
            return null;
        }

        return {
            ...source,
            id,
            filename:
                source.filename ||
                source.name ||
                `zero-file-${id}`,

            mime:
                source.mime ||
                source.content_type ||
                "",

            kind: getKind(source),

            size: Number(source.size) || 0
        };
    }

    function validateFile(file) {
        if (!(file instanceof Blob)) {
            throw new Error("Файл не выбран.");
        }

        if (file.size <= 0) {
            throw new Error("Выбран пустой файл.");
        }

        if (file.size > MAX_SIZE) {
            throw new Error(
                "Размер файла превышает 25 МБ."
            );
        }
    }

    // =========================================================
    // 02. PROTECTED FILE ACCESS
    // =========================================================

    async function fetchAttachment(attachment, signal) {
        const item = normalizeAttachment(attachment);

        if (!item) {
            throw new Error("Вложение недоступно.");
        }

        const blob = await Z.api(
            `/api/media/${item.id}`,
            {
                responseType: "blob",
                timeout: 120000,
                signal
            }
        );

        return blob;
    }

    function releaseElement(root) {
        if (!root) return;

        for (const [element, resource] of
            elementResources) {
            if (element === root || root.contains(element)) {
                resource.controller?.abort();

                if (resource.url) {
                    URL.revokeObjectURL(resource.url);
                }

                if (resource.player) {
                    resource.player.pause();
                }

                elementResources.delete(element);
            }
        }
    }

    function releaseAll() {
        for (const resource of elementResources.values()) {
            resource.controller?.abort();

            if (resource.url) {
                URL.revokeObjectURL(resource.url);
            }

            resource.player?.pause();
        }

        elementResources.clear();
    }

    async function attachSource(
        element,
        attachment,
        player = null
    ) {
        const existing = elementResources.get(element);

        if (existing?.url) {
            return existing.url;
        }

        if (existing?.promise) {
            return existing.promise;
        }

        const generation = media.generation;

        const controller = new AbortController();

        const resource = {
            controller,
            player,
            url: null,
            promise: null
        };

        elementResources.set(element, resource);

        resource.promise = (async () => {
            const blob = await fetchAttachment(
                attachment,
                controller.signal
            );

            if (
                generation !== media.generation ||
                controller.signal.aborted ||
                elementResources.get(element) !== resource
            ) {
                throw new DOMException(
                    "Загрузка отменена",
                    "AbortError"
                );
            }

            resource.url = URL.createObjectURL(blob);

            element.src = resource.url;

            return resource.url;
        })();

        try {
            return await resource.promise;
        } catch (error) {
            if (elementResources.get(element) === resource) {
                elementResources.delete(element);
            }

            throw error;
        }
    }

    async function download(attachment) {
        const item = normalizeAttachment(attachment);

        if (!item) return;

        Z.globalLoading(true);

        try {
            const blob = await fetchAttachment(item);

            const url = URL.createObjectURL(blob);

            const link = create("a");

            link.href = url;

            link.download = item.filename.replace(
                /[\\/:*?"<>|]/g,
                "_"
            );

            document.body.appendChild(link);

            link.click();

            link.remove();

            setTimeout(() => {
                URL.revokeObjectURL(url);
            }, 30000);
        } finally {
            Z.globalLoading(false);
        }
    }

    // =========================================================
    // 03. ATTACHMENT SELECTION
    // =========================================================

    function revokePreview() {
        if (media.previewURL) {
            URL.revokeObjectURL(media.previewURL);

            media.previewURL = null;
        }
    }

    function clearSelected() {
        revokePreview();

        media.selected = null;
        media.selectedClientId = null;

        clear("attachmentPreviewContent");

        hide("attachmentPreview");

        text("attachmentName", "");
        text("attachmentSize", "");

        for (const id of [
            "mediaInput",
            "fileInput",
            "audioInput"
        ]) {
            setValue(id, "");
        }

        Z.chat?.updateComposerButtons?.();
    }

    function selectFile(file) {
        validateFile(file);

        if (media.upload) {
            throw new Error(
                "Дождитесь текущей отправки."
            );
        }

        if (Z.chat?.state?.editing) {
            throw new Error(
                "Сначала завершите редактирование."
            );
        }

        clearSelected();

        media.selected = file;

        media.selectedClientId = clientId();

        const container = $("attachmentPreviewContent");

        const kind = getKind(file);

        text("attachmentName", file.name);

        text("attachmentSize", formatBytes(file.size));

        if (container) {
            clear(container);

            if (kind === "image" ||
                kind === "video" ||
                kind === "circle") {
                media.previewURL =
                    URL.createObjectURL(file);

                const element = create(
                    kind === "image" ? "img" : "video"
                );

                element.src = media.previewURL;

                element.style.width = "100%";
                element.style.height = "100%";

                element.style.objectFit = "cover";

                if (kind !== "image") {
                    element.muted = true;
                    element.playsInline = true;
                }

                if (kind === "circle") {
                    element.style.borderRadius = "50%";
                }

                container.appendChild(element);
            } else if (
                kind === "audio" ||
                kind === "voice"
            ) {
                media.previewURL =
                    URL.createObjectURL(file);

                const audio = create("audio");

                audio.controls = true;
                audio.src = media.previewURL;

                audio.style.maxWidth = "100%";

                container.appendChild(audio);
            } else {
                container.appendChild(
                    create("span", "document-icon", "📎")
                );
            }
        }

        show("attachmentPreview");

        Z.chat?.updateComposerButtons?.();

        Z.closeMenus();
    }

    // =========================================================
    // 04. FILE UPLOAD WITH PROGRESS
    // =========================================================

    function setUploadProgress(number) {
        const percent = Math.max(
            0,
            Math.min(100, Math.round(number))
        );

        const progress = $("uploadProgress");

        if (progress) {
            if (progress.tagName === "PROGRESS") {
                progress.max = 100;
                progress.value = percent;
            } else {
                progress.style.width = `${percent}%`;
            }

            progress.setAttribute(
                "aria-valuenow",
                String(percent)
            );
        }

        text("uploadProgressText", `${percent}%`);
    }

    function uploadFile(file, peerId, caption, id) {
        return new Promise((resolve, reject) => {
            validateFile(file);

            if (!state.token) {
                reject(new Error("Необходим вход."));

                return;
            }

            const generation = state.sessionGeneration;

            const form = new FormData();

            form.append("file", file, file.name);

            form.append(
                "receiver_id",
                String(peerId)
            );

            form.append("client_id", id);

            form.append("caption", caption);

            const xhr = new XMLHttpRequest();

            media.upload = xhr;

            xhr.open("POST", "/api/media/send");

            xhr.timeout = 240000;

            xhr.setRequestHeader(
                "Authorization",
                `Bearer ${state.token}`
            );

            xhr.setRequestHeader(
                "Accept",
                "application/json"
            );

            xhr.upload.onprogress = (event) => {
                if (event.lengthComputable) {
                    setUploadProgress(
                        event.loaded / event.total * 100
                    );
                }
            };

            xhr.onload = () => {
                if (generation !== state.sessionGeneration) {
                    reject(
                        new DOMException(
                            "Сессия изменена",
                            "AbortError"
                        )
                    );

                    return;
                }

                let result = {};

                try {
                    result = JSON.parse(xhr.responseText);
                } catch {
                    // Handled by response status below.
                }

                if (xhr.status === 401) {
                    Z.expireSession();

                    reject(
                        new Z.APIError(
                            "Сессия завершена.",
                            401
                        )
                    );

                    return;
                }

                if (
                    xhr.status >= 200 &&
                    xhr.status < 300 &&
                    result.message
                ) {
                    resolve(result);

                    return;
                }

                reject(
                    new Z.APIError(
                        result.error ||
                        "Не удалось отправить файл.",
                        xhr.status,
                        result
                    )
                );
            };

            xhr.onerror = () => {
                reject(
                    new Error(
                        "Ошибка сети. Повторите отправку."
                    )
                );
            };

            xhr.ontimeout = () => {
                reject(
                    new Error(
                        "Истекло время загрузки файла."
                    )
                );
            };

            xhr.onabort = () => {
                reject(
                    new DOMException(
                        "Загрузка отменена",
                        "AbortError"
                    )
                );
            };

            xhr.send(form);
        });
    }

    async function sendSelected() {
        const file = media.selected;

        const peerId = Z.chat?.state?.peerId;

        if (!file || !peerId || media.upload) return;

        if (Z.chat.state.blocked) return;

        const caption = value("messageInput").trim();

        if (Array.from(caption).length > 2000) {
            toast(
                "Подпись не должна превышать 2000 символов.",
                "error"
            );

            return;
        }

        const id = media.selectedClientId || clientId();

        media.selectedClientId = id;

        const generation = media.generation;

        show("uploadProgressBox");

        setUploadProgress(0);

        try {
            const request = uploadFile(
                file,
                peerId,
                caption,
                id
            );

            Z.chat?.updateComposerButtons?.();

            const result = await request;

            if (generation !== media.generation) return;

            Z.chat?.acceptSentMessage?.(
                result.message
            );

            if (media.selected === file) {
                if (
                    value("messageInput").trim() === caption
                ) {
                    setValue("messageInput", "");

                    $("messageInput")?.dispatchEvent(
                        new Event("input", {
                            bubbles: true
                        })
                    );
                }

                clearSelected();
            }

            setUploadProgress(100);
        } catch (error) {
            if (error.name !== "AbortError") {
                reportError(error);

                if (error.status === 409) {
                    media.selectedClientId = clientId();
                }
            }
        } finally {
            if (generation === media.generation) {
                media.upload = null;

                hide("uploadProgressBox");

                Z.chat?.updateComposerButtons?.();
            }
        }
    }

    function cancelUpload() {
        if (media.upload) {
            media.upload.abort();

            media.upload = null;
        }

        hide("uploadProgressBox");

        Z.chat?.updateComposerButtons?.();
    }

    // =========================================================
    // 05. MESSAGE ATTACHMENTS
    // =========================================================

    function renderDocument(container, item) {
        const card = create(
            "div",
            "document-card"
        );

        const icon = create(
            "div",
            "document-icon",
            "📄"
        );

        const content = create(
            "div",
            "document-info"
        );

        content.append(
            create(
                "div",
                "document-name",
                item.filename
            ),

            create(
                "div",
                "document-size",
                formatBytes(item.size)
            )
        );

        const downloadButton = create(
            "button",
            "document-download",
            "↓"
        );

        downloadButton.type = "button";
        downloadButton.title = "Скачать файл";

        downloadButton.addEventListener("click", () => {
            download(item).catch(reportError);
        });

        card.append(icon, content, downloadButton);

        container.appendChild(card);
    }

    function renderImage(container, item, message) {
        const image = create(
            "img",
            "message-image"
        );

        image.alt = item.filename;
        image.loading = "lazy";
        image.decoding = "async";

        image.style.cursor = "zoom-in";

        image.addEventListener("click", () => {
            openViewer([{
                ...message,
                attachment: item
            }], 0).catch(reportError);
        });

        container.appendChild(image);

        lazyLoad(image, item);
    }

    function lazyLoad(element, item, player = null) {
        const load = () => {
            attachSource(element, item, player)
                .catch((error) => {
                    if (error.name === "AbortError") return;

                    const button = create(
                        "button",
                        "secondary-button",
                        "Повторить загрузку"
                    );

                    button.type = "button";

                    button.addEventListener("click", () => {
                        button.remove();

                        load();
                    });

                    element.parentElement?.appendChild(
                        button
                    );
                });
        };

        if (!("IntersectionObserver" in window)) {
            load();
            return;
        }

        const observer = new IntersectionObserver(
            (entries) => {
                if (entries.some((entry) =>
                    entry.isIntersecting
                )) {
                    observer.disconnect();

                    load();
                }
            },
            { rootMargin: "350px" }
        );

        observer.observe(element);

        setTimeout(() => {
            if (!element.isConnected) {
                observer.disconnect();
            }
        }, 60000);
    }

    function managePlayback(player) {
        player.addEventListener("play", () => {
            if (activePlayer && activePlayer !== player) {
                activePlayer.pause();
            }

            activePlayer = player;
        });

        player.addEventListener("ended", () => {
            if (activePlayer === player) {
                activePlayer = null;
            }
        });
    }

    function renderVideo(container, item) {
        const video = create(
            "video",
            "message-video"
        );

        video.controls = true;
        video.playsInline = true;
        video.preload = "metadata";

        video.style.maxWidth = "100%";

        managePlayback(video);

        container.appendChild(video);

        lazyLoad(video, item, video);
    }

    function renderAudio(container, item) {
        const audio = create("audio");

        audio.controls = true;
        audio.preload = "metadata";

        audio.style.width = "100%";

        managePlayback(audio);

        container.appendChild(audio);

        lazyLoad(audio, item, audio);
    }

    function drawWaveform(canvas, progress = 0) {
        if (!canvas) return;

        const context = canvas.getContext("2d");

        if (!context) return;

        const width = canvas.clientWidth || 155;
        const height = canvas.clientHeight || 36;

        const ratio = window.devicePixelRatio || 1;

        canvas.width = width * ratio;
        canvas.height = height * ratio;

        context.scale(ratio, ratio);

        const bars = Math.max(10, Math.floor(width / 4));

        for (let i = 0; i < bars; i++) {
            const level =
                0.20 +
                0.55 * Math.abs(Math.sin(i * 1.27)) +
                0.15 * Math.abs(Math.cos(i * 0.71));

            const barHeight = height * level;

            context.fillStyle = i / bars < progress
                ? "#ffffff"
                : "rgba(205,185,255,.55)";

            context.fillRect(
                i * 4,
                (height - barHeight) / 2,
                2.4,
                barHeight
            );
        }
    }

    function renderVoice(container, item) {
        const root = Z.cloneTemplate(
            "voiceMessageTemplate"
        );

        const audio = root.querySelector("audio");

        const playButton =
            root.querySelector(".voice-play");

        const seek =
            root.querySelector(".voice-seek");

        const duration =
            root.querySelector(".voice-duration");

        const speed =
            root.querySelector(".voice-speed");

        const canvas =
            root.querySelector(".voice-waveform");

        if (!audio || !playButton) {
            renderAudio(container, item);
            return;
        }

        audio.preload = "metadata";

        managePlayback(audio);

        playButton.type = "button";

        text(playButton, "▶");

        playButton.addEventListener("click", async () => {
            try {
                if (!audio.src) {
                    await attachSource(audio, item, audio);
                }

                if (audio.paused) {
                    await audio.play();
                } else {
                    audio.pause();
                }
            } catch (error) {
                reportError(error);
            }
        });

        audio.addEventListener("play", () => {
            text(playButton, "Ⅱ");
        });

        audio.addEventListener("pause", () => {
            text(playButton, "▶");
        });

        audio.addEventListener("loadedmetadata", () => {
            if (Number.isFinite(audio.duration)) {
                text(
                    duration,
                    formatDuration(audio.duration)
                );
            }
        });

        audio.addEventListener("timeupdate", () => {
            const progress =
                Number.isFinite(audio.duration) &&
                audio.duration > 0
                    ? audio.currentTime / audio.duration
                    : 0;

            if (seek) {
                seek.value = String(progress * 100);
            }

            text(
                duration,
                formatDuration(audio.currentTime)
            );

            drawWaveform(canvas, progress);
        });

        if (seek) {
            seek.min = "0";
            seek.max = "100";
            seek.step = "0.1";

            seek.addEventListener("input", () => {
                if (Number.isFinite(audio.duration)) {
                    audio.currentTime =
                        Number(seek.value) / 100 *
                        audio.duration;
                }
            });
        }

        if (speed) {
            const speeds = [1, 1.5, 2, 0.75];

            let index = 0;

            speed.type = "button";

            text(speed, "1×");

            speed.addEventListener("click", () => {
                index = (index + 1) % speeds.length;

                audio.playbackRate = speeds[index];

                text(speed, `${speeds[index]}×`);
            });
        }

        if (item.duration) {
            text(duration, formatDuration(item.duration));
        }

        container.appendChild(root);

        requestAnimationFrame(() => {
            drawWaveform(canvas);
        });
    }

    function renderCircle(container, item) {
        const root = cloneTemplate(
            "circleMessageTemplate"
        );

        const video = root.querySelector(
            ".circle-video"
        );

        const button = root.querySelector(
            ".circle-play"
        );

        const duration = root.querySelector(
            ".circle-duration"
        );

        if (!video || !button) {
            renderVideo(container, item);
            return;
        }

        video.playsInline = true;
        video.preload = "metadata";

        video.style.objectFit = "cover";
        video.style.borderRadius = "50%";

        button.type = "button";
        button.style.color = "#fff";

        text(button, "▶");

        managePlayback(video);

        async function toggle() {
            if (!video.src) {
                await attachSource(video, item, video);
            }

            if (video.paused) {
                video.muted = false;

                await video.play();
            } else {
                video.pause();
            }
        }

        button.addEventListener("click", () => {
            toggle().catch(reportError);
        });

        video.addEventListener("click", () => {
            toggle().catch(reportError);
        });

        video.addEventListener("play", () => {
            hide(button);
        });

        video.addEventListener("pause", () => {
            show(button);
        });

        video.addEventListener("loadedmetadata", () => {
            if (Number.isFinite(video.duration)) {
                text(duration, formatDuration(video.duration));
            }
        });

        video.addEventListener("timeupdate", () => {
            text(
                duration,
                formatDuration(video.currentTime)
            );

            const progress = Number.isFinite(video.duration)
                ? video.currentTime / video.duration
                : 0;

            root.style.setProperty(
                "--circle-progress",
                `${Math.round(progress * 360)}deg`
            );
        });

        container.appendChild(root);

        lazyLoad(video, item, video);
    }

    function renderAttachment(container, attachment, message) {
        const item = normalizeAttachment(attachment);

        if (!item || !container) return;

        clear(container);

        switch (item.kind) {
            case "image":
                renderImage(container, item, message);
                break;

            case "video":
                renderVideo(container, item);
                break;

            case "audio":
                renderAudio(container, item);
                break;

            case "voice":
                renderVoice(container, item);
                break;

            case "circle":
                renderCircle(container, item);
                break;

            default:
                renderDocument(container, item);
        }
    }

    // =========================================================
    // 06. RECORDING
    // =========================================================

    function ensureRecordingSupport() {
        if (
            !window.isSecureContext ||
            !navigator.mediaDevices?.getUserMedia ||
            !window.MediaRecorder
        ) {
            throw new Error(
                "Запись недоступна. Нужен HTTPS и браузер с поддержкой записи."
            );
        }
    }

    function supportedMime(kind) {
        const types = kind === "circle"
            ? [
                "video/webm;codecs=vp8,opus",
                "video/webm",
                "video/mp4"
            ]
            : [
                "audio/webm;codecs=opus",
                "audio/ogg;codecs=opus",
                "audio/mp4",
                "audio/webm"
            ];

        return types.find((type) =>
            MediaRecorder.isTypeSupported(type)
        ) || "";
    }

    function stopStream() {
        if (media.stream) {
            for (const track of media.stream.getTracks()) {
                track.stop();
            }

            media.stream = null;
        }

        if ($("circleCameraPreview")) {
            $("circleCameraPreview").srcObject = null;
        }
    }

    function recordingSeconds() {
        const end = media.pausedAt || Date.now();

        return Math.max(
            0,
            (end - media.startedAt - media.pausedDuration) /
                1000
        );
    }

    function startRecordingTimer() {
        clearInterval(media.timer);

        media.startedAt = Date.now();
        media.pausedAt = 0;
        media.pausedDuration = 0;

        media.timer = setInterval(() => {
            const seconds = recordingSeconds();

            const formatted = formatDuration(seconds);

            text("recordingTime", formatted);
            text("circleTimer", formatted);

            if (
                media.recordingKind === "circle" &&
                seconds >= 60
            ) {
                finishRecording();
            }
        }, 250);
    }

    function recordingFile(blob, kind) {
        const mime = blob.type.split(";")[0];

        let extension = "webm";

        if (mime === "audio/ogg") extension = "ogg";
        if (mime === "audio/mp4") extension = "m4a";
        if (mime === "video/mp4") extension = "mp4";

        return new File(
            [blob],
            `${kind}-${Date.now()}.${extension}`,
            { type: mime }
        );
    }

    function stopWaveAnimation() {
        if (waveformAnimation) {
            cancelAnimationFrame(waveformAnimation);
        }

        waveformAnimation = null;

        if (audioAnalyser) {
            audioAnalyser.context.close()
                .catch(() => {});

            audioAnalyser = null;
        }
    }

    function animateRecording(stream) {
        const canvas = $("recordingWaveform");

        if (
            !canvas ||
            canvas.tagName !== "CANVAS" ||
            !Z.animationEnabled("recording")
        ) return;

        try {
            const Context =
                window.AudioContext ||
                window.webkitAudioContext;

            if (!Context) return;

            const context = new Context();

            const analyser = context.createAnalyser();

            analyser.fftSize = 256;

            context.createMediaStreamSource(stream)
                .connect(analyser);

            audioAnalyser = { context, analyser };

            const data = new Uint8Array(
                analyser.frequencyBinCount
            );

            const drawing = canvas.getContext("2d");

            function draw() {
                if (!audioAnalyser || !drawing) return;

                analyser.getByteFrequencyData(data);

                const width = canvas.width;
                const height = canvas.height;

                drawing.clearRect(0, 0, width, height);

                drawing.fillStyle = "#c6a8ff";

                for (let i = 0; i < 45; i++) {
                    const level = data[i] / 255;

                    const size = Math.max(
                        3,
                        level * height
                    );

                    drawing.fillRect(
                        i * width / 45,
                        (height - size) / 2,
                        Math.max(1, width / 45 - 2),
                        size
                    );
                }

                waveformAnimation =
                    requestAnimationFrame(draw);
            }

            draw();
        } catch {
            // Recording can continue without visualization.
        }
    }

    function beginRecorder(kind, stream) {
        const mime = supportedMime(kind);

        const options = {
            audioBitsPerSecond: 96000
        };

        if (kind === "circle") {
            options.videoBitsPerSecond = 1300000;
        }

        if (mime) {
            options.mimeType = mime;
        }

        const recorder = new MediaRecorder(
            stream,
            options
        );

        const generation = media.captureGeneration;

        media.recording = recorder;
        media.recordingKind = kind;

        media.chunks = [];

        recorderCancelled = false;

        let totalSize = 0;

        recorder.ondataavailable = (event) => {
            if (
                generation !== media.captureGeneration ||
                !event.data?.size
            ) return;

            media.chunks.push(event.data);

            totalSize += event.data.size;

            if (totalSize >= MAX_SIZE - 300000) {
                finishRecording();
            }
        };

        recorder.onerror = () => {
            cancelRecording();

            toast("Не удалось завершить запись.", "error");
        };

        recorder.onstop = () => {
            if (generation !== media.captureGeneration) {
                return;
            }

            clearInterval(media.timer);

            stopWaveAnimation();

            stopStream();

            media.recording = null;
            media.recordingKind = null;

            hide("recordingBar");

            Z.chat?.updateComposerButtons?.();

            if (recorderCancelled || !media.chunks.length) {
                media.chunks = [];
                return;
            }

            const blob = new Blob(media.chunks, {
                type: recorder.mimeType || mime
            });

            media.chunks = [];

            try {
                const file = recordingFile(blob, kind);

                validateFile(file);

                if (kind === "circle") {
                    media.circleFile = file;

                    showCirclePreview(file);
                } else {
                    selectFile(file);

                    toast(
                        "Голосовое записано. Нажмите отправить.",
                        "success"
                    );
                }
            } catch (error) {
                reportError(error);
            }
        };

        recorder.start(1000);

        startRecordingTimer();

        if (kind === "voice") {
            show("recordingBar");

            animateRecording(stream);
        }

        Z.chat?.updateComposerButtons?.();
    }

    async function startVoiceRecording() {
        if (
            media.recording ||
            media.upload ||
            !Z.chat?.state?.peerId
        ) return;

        ensureRecordingSupport();

        const generation = ++media.captureGeneration;

        const stream = await navigator.mediaDevices
            .getUserMedia({
                audio: {
                    echoCancellation: true,
                    noiseSuppression: true,
                    autoGainControl: true
                }
            });

        if (generation !== media.captureGeneration) {
            stream.getTracks().forEach((track) => {
                track.stop();
            });

            return;
        }

        media.stream = stream;

        try {
            beginRecorder("voice", stream);
        } catch (error) {
            stopStream();

            throw error;
        }
    }

    function pauseRecording() {
        const recorder = media.recording;

        if (!recorder) return;

        if (recorder.state === "recording") {
            recorder.pause();

            media.pausedAt = Date.now();

            text("pauseRecording", "▶");
        } else if (recorder.state === "paused") {
            recorder.resume();

            media.pausedDuration +=
                Date.now() - media.pausedAt;

            media.pausedAt = 0;

            text("pauseRecording", "Ⅱ");
        }
    }

    function finishRecording() {
        const recorder = media.recording;

        if (!recorder || recorder.state === "inactive") {
            return;
        }

        recorder.stop();
    }

    function cancelRecording() {
        recorderCancelled = true;

        media.captureGeneration += 1;

        clearInterval(media.timer);

        const recorder = media.recording;

        if (recorder && recorder.state !== "inactive") {
            try {
                recorder.stop();
            } catch {
                // Recorder may already be stopping.
            }
        }

        media.recording = null;
        media.recordingKind = null;

        media.chunks = [];

        stopStream();

        stopWaveAnimation();

        hide("recordingBar");

        text("recordingTime", "00:00");
        text("pauseRecording", "Ⅱ");

        Z.chat?.updateComposerButtons?.();
    }

    // =========================================================
    // 07. VIDEO CIRCLES
    // =========================================================

    function revokeCircleURL() {
        if (circleURL) {
            URL.revokeObjectURL(circleURL);

            circleURL = null;
        }
    }

    async function openCircleRecorder() {
        ensureRecordingSupport();

        if (media.recording || media.upload) return;

        cancelRecording();

        media.circleFile = null;

        revokeCircleURL();

        const generation = ++media.captureGeneration;

        openDialog("circleRecorder");

        show("startCircleRecording");
        show("switchCamera");

        hide("stopCircleRecording");
        hide("sendCircleRecording");

        text("circleTimer", "00:00");

        const video = $("circleCameraPreview");

        if (video) {
            video.removeAttribute("src");
            video.controls = false;
            video.muted = true;
            video.playsInline = true;
        }

        try {
            const stream = await navigator.mediaDevices
                .getUserMedia({
                    video: {
                        facingMode: {
                            ideal: media.facingMode
                        },
                        width: { ideal: 720 },
                        height: { ideal: 720 }
                    },
                    audio: true
                });

            if (
                generation !== media.captureGeneration ||
                !$("circleRecorder")?.open
            ) {
                stream.getTracks().forEach(
                    (track) => track.stop()
                );

                return;
            }

            media.stream = stream;

            if (video) {
                video.srcObject = stream;

                video.style.transform =
                    media.facingMode === "user"
                        ? "scaleX(-1)"
                        : "";

                await video.play();
            }
        } catch (error) {
            cancelRecording();

            closeDialog("circleRecorder");

            throw error;
        }
    }

    function startCircleCapture() {
        if (!media.stream || media.recording) return;

        try {
            beginRecorder("circle", media.stream);

            hide("startCircleRecording");
            hide("switchCamera");

            show("stopCircleRecording");
        } catch (error) {
            cancelRecording();

            reportError(error);
        }
    }

    function showCirclePreview(file) {
        const video = $("circleCameraPreview");

        if (!video) return;

        revokeCircleURL();

        circleURL = URL.createObjectURL(file);

        video.srcObject = null;

        video.src = circleURL;

        video.controls = true;

        video.muted = false;

        video.style.transform = "";

        hide("startCircleRecording");
        hide("stopCircleRecording");
        hide("switchCamera");

        show("sendCircleRecording");

        video.play().catch(() => {});
    }

    async function sendCircle() {
        if (!media.circleFile) return;

        const file = media.circleFile;

        media.circleFile = null;

        selectFile(file);

        closeDialog("circleRecorder");

        await sendSelected();
    }

    function cleanupCircle() {
        cancelRecording();

        media.circleFile = null;

        const preview = $("circleCameraPreview");

        if (preview) {
            preview.pause();

            preview.removeAttribute("src");

            preview.srcObject = null;

            preview.load();
        }

        revokeCircleURL();
    }

    // =========================================================
    // 08. GALLERY
    // =========================================================

    function galleryAttachment(item) {
        if (item.attachment) {
            return normalizeAttachment(item.attachment);
        }

        if (item.attachment_id) {
            return normalizeAttachment({
                ...item,
                id: item.attachment_id
            });
        }

        return normalizeAttachment(item);
    }

    function renderGallery() {
        const grid = $("galleryGrid");

        if (!grid) return;

        releaseElement(grid);

        clear(grid);

        visible(
            "galleryEmpty",
            !media.galleryItems.length
        );

        visible(
            "galleryLoadMore",
            media.galleryMore
        );

        media.galleryItems.forEach((item, index) => {
            const attachment = galleryAttachment(item);

            if (!attachment) return;

            const card = create(
                "button",
                "gallery-item"
            );

            card.type = "button";

            card.title = attachment.filename;

            if (attachment.kind === "image") {
                const image = create("img");

                image.alt = attachment.filename;

                image.loading = "lazy";

                card.appendChild(image);

                lazyLoad(image, attachment);
            } else if (
                attachment.kind === "video" ||
                attachment.kind === "circle"
            ) {
                const video = create("video");

                video.muted = true;

                video.playsInline = true;

                video.preload = "metadata";

                card.appendChild(video);

                const icon = create(
                    "span",
                    "gallery-item-kind",
                    attachment.kind === "circle"
                        ? "◉"
                        : "▶"
                );

                card.appendChild(icon);
            } else {
                const icon = create(
                    "span",
                    "gallery-item-kind",
                    attachment.kind === "voice"
                        ? "🎙"
                        : attachment.kind === "audio"
                            ? "🎵"
                            : "📎"
                );

                card.appendChild(icon);
            }

            const caption = create(
                "span",
                "gallery-item-caption",
                item.body ||
                item.caption ||
                attachment.filename
            );

            card.appendChild(caption);

            card.addEventListener("click", () => {
                openViewer(
                    media.galleryItems,
                    index
                ).catch(reportError);
            });

            grid.appendChild(card);
        });
    }

    async function loadGallery(append = false) {
        if (
            !media.galleryPeerId ||
            media.galleryLoading
        ) return;

        const generation = media.galleryGeneration;

        media.galleryLoading = true;

        try {
            const result = await get(
                query(
                    `/api/chats/${media.galleryPeerId}/gallery`,
                    {
                        kind: media.galleryKind,
                        limit: 48,

                        before: append
                            ? media.galleryBefore
                            : null
                    }
                )
            );

            if (generation !== media.galleryGeneration) {
                return;
            }

            const items = result.items || [];

            media.galleryItems = append
                ? [...media.galleryItems, ...items]
                : items;

            media.galleryBefore =
                result.next_before ?? null;

            media.galleryMore =
                Boolean(result.has_more) &&
                Boolean(media.galleryBefore);

            renderGallery();
        } finally {
            if (generation === media.galleryGeneration) {
                media.galleryLoading = false;
            }
        }
    }

    async function openGallery(peerId, kind = "all") {
        media.galleryGeneration += 1;

        media.galleryPeerId = Number(peerId);

        media.galleryKind = kind;

        media.galleryItems = [];

        media.galleryBefore = null;
        media.galleryMore = false;
        media.galleryLoading = false;

        const grid = $("galleryGrid");

        if (grid) {
            releaseElement(grid);
            clear(grid);
        }

        hide("galleryEmpty");
        hide("galleryLoadMore");

        $$("[data-gallery]").forEach((button) => {
            button.classList.toggle(
                "active",
                button.dataset.gallery === kind
            );
        });

        openDialog("galleryDialog");

        await loadGallery(false);
    }

    // =========================================================
    // 09. MEDIA VIEWER
    // =========================================================

    function releaseViewer() {
        media.viewerGeneration += 1;

        const container = $("viewerContent");

        if (container) {
            container.querySelectorAll("audio, video")
                .forEach((player) => player.pause());

            clear(container);
        }

        if (viewerURL) {
            URL.revokeObjectURL(viewerURL);

            viewerURL = null;
        }
    }

    async function renderViewer() {
        releaseViewer();

        const generation = media.viewerGeneration;

        const item = media.viewerItems[
            media.viewerIndex
        ];

        const attachment = galleryAttachment(item);

        if (!attachment) return;

        text("viewerTitle", attachment.filename);

        text(
            "viewerCaption",
            item.body || item.caption || ""
        );

        visible(
            "viewerPrevious",
            media.viewerItems.length > 1
        );

        visible(
            "viewerNext",
            media.viewerItems.length > 1
        );

        const container = $("viewerContent");

        if (!container) return;

        if (attachment.kind === "file") {
            renderDocument(container, attachment);
            return;
        }

        text(container, "Загрузка…");

        const blob = await fetchAttachment(attachment);

        if (
            generation !== media.viewerGeneration ||
            !$("mediaViewer")?.open
        ) return;

        clear(container);

        viewerURL = URL.createObjectURL(blob);

        let element;

        if (attachment.kind === "image") {
            element = create("img");

            element.alt = attachment.filename;
        } else if (
            attachment.kind === "video" ||
            attachment.kind === "circle"
        ) {
            element = create("video");

            element.controls = true;
            element.playsInline = true;

            managePlayback(element);

            if (attachment.kind === "circle") {
                element.style.borderRadius = "50%";
                element.style.aspectRatio = "1";
                element.style.objectFit = "cover";
            }
        } else {
            element = create("audio");

            element.controls = true;

            managePlayback(element);
        }

        element.src = viewerURL;

        element.style.maxWidth = "100%";
        element.style.maxHeight = "75dvh";

        container.appendChild(element);
    }

    async function openViewer(items, index = 0) {
        media.viewerItems = [...items];

        media.viewerIndex = index;

        openDialog("mediaViewer");

        await renderViewer();
    }

    function moveViewer(direction) {
        const total = media.viewerItems.length;

        if (!total) return;

        media.viewerIndex =
            (media.viewerIndex + direction + total) %
            total;

        renderViewer().catch(reportError);
    }

    // =========================================================
    // 10. EVENTS
    // =========================================================

    function init() {
        if (media.initialized) return;

        media.initialized = true;

        listen("attachmentButton", "click", (event) => {
            event.preventDefault();

            Z.togglePopup(
                "attachmentMenu",
                event.currentTarget
            );
        });

        $$("[data-attachment]").forEach((button) => {
            button.addEventListener("click", () => {
                Z.closeMenus();

                const type = button.dataset.attachment;

                if (type === "circle") {
                    openCircleRecorder().catch(reportError);
                    return;
                }

                const inputs = {
                    media: "mediaInput",
                    file: "fileInput",
                    audio: "audioInput"
                };

                $(inputs[type])?.click();
            });
        });

        ["mediaInput", "fileInput", "audioInput"]
            .forEach((id) => {
                listen(id, "change", (event) => {
                    const file = event.target.files?.[0];

                    event.target.value = "";

                    if (!file) return;

                    try {
                        selectFile(file);
                    } catch (error) {
                        reportError(error);
                    }
                });
            });

        listen("removeAttachment", "click", () => {
            if (media.upload) {
                cancelUpload();
            }

            clearSelected();
        });

        listen("cancelUpload", "click", cancelUpload);

        listen("voiceButton", "click", (event) => {
            event.preventDefault();

            startVoiceRecording().catch(reportError);
        });

        listen("pauseRecording", "click", pauseRecording);

        listen("finishRecording", "click", finishRecording);

        listen("cancelRecording", "click", cancelRecording);

        listen("circleButton", "click", (event) => {
            event.preventDefault();

            openCircleRecorder().catch(reportError);
        });

        listen(
            "startCircleRecording",
            "click",
            startCircleCapture
        );

        listen(
            "stopCircleRecording",
            "click",
            finishRecording
        );

        listen("switchCamera", "click", () => {
            if (media.recording) return;

            media.facingMode =
                media.facingMode === "user"
                    ? "environment"
                    : "user";

            openCircleRecorder().catch(reportError);
        });

        listen("sendCircleRecording", "click", () => {
            sendCircle().catch(reportError);
        });

        listen("cancelCircleRecording", "click", () => {
            cleanupCircle();

            closeDialog("circleRecorder");
        });

        listen("circleRecorder", "close", cleanupCircle);

        listen("galleryLoadMore", "click", () => {
            loadGallery(true).catch(reportError);
        });

        $$("[data-gallery]").forEach((button) => {
            button.addEventListener("click", () => {
                openGallery(
                    media.galleryPeerId,
                    button.dataset.gallery
                ).catch(reportError);
            });
        });

        listen("galleryDialog", "close", () => {
            media.galleryGeneration += 1;

            releaseElement($("galleryGrid"));

            clear("galleryGrid");
        });

        listen("viewerPrevious", "click", () => {
            moveViewer(-1);
        });

        listen("viewerNext", "click", () => {
            moveViewer(1);
        });

        listen("viewerDownload", "click", () => {
            const item = media.viewerItems[
                media.viewerIndex
            ];

            download(
                galleryAttachment(item)
            ).catch(reportError);
        });

        listen("mediaViewer", "close", releaseViewer);

        listen("messageInput", "paste", (event) => {
            const file = event.clipboardData?.files?.[0];

            if (!file) return;

            event.preventDefault();

            try {
                selectFile(file);
            } catch (error) {
                reportError(error);
            }
        });

        listen("conversation", "dragover", (event) => {
            if (event.dataTransfer?.types?.includes("Files")) {
                event.preventDefault();
            }
        });

        listen("conversation", "drop", (event) => {
            const file = event.dataTransfer?.files?.[0];

            if (!file) return;

            event.preventDefault();

            try {
                selectFile(file);
            } catch (error) {
                reportError(error);
            }
        });

        document.addEventListener("keydown", (event) => {
            if (!$("mediaViewer")?.open) return;

            if (event.key === "ArrowLeft") {
                moveViewer(-1);
            }

            if (event.key === "ArrowRight") {
                moveViewer(1);
            }
        });
    }

    function resetConversation() {
        media.generation += 1;

        cancelUpload();

        cancelRecording();

        clearSelected();

        if ($("circleRecorder")?.open) {
            closeDialog("circleRecorder");
        }

        cleanupCircle();

        releaseElement($("messagesList"));
    }

    function start() {
        media.started = true;
    }

    function stop() {
        media.started = false;

        resetConversation();

        releaseViewer();

        releaseAll();

        media.galleryGeneration += 1;

        media.galleryItems = [];
        media.viewerItems = [];

        media.galleryPeerId = null;

        activePlayer?.pause();

        activePlayer = null;
    }

    Object.assign(Media, {
        init,
        start,
        stop,

        resetConversation,

        getKind,
        selectFile,

        clearSelected,
        sendSelected,

        download,
        fetchAttachment,

        renderAttachment,
        releaseElement,

        openGallery,
        openViewer,

        startVoiceRecording,
        openCircleRecorder,

        hasAttachment: () => Boolean(media.selected),

        uploading: () => Boolean(media.upload),

        isRecording: () => Boolean(media.recording)
    });

})();
