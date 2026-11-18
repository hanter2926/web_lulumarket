(function () {
    'use strict';

    const MAX_SEARCH_QUERY_LENGTH = 200;
    let activeRecognition = null;
    let activeForm = null;

    function setStatus(form, message, state) {
        const status = form.querySelector('.voice-search-status');
        if (!status) return;
        status.textContent = message;
        status.dataset.state = state || '';
    }

    function setListening(form, listening) {
        const microphone = form.querySelector('.voice-search-button');
        const cancel = form.querySelector('.voice-search-cancel');
        if (microphone) {
            microphone.disabled = listening;
            microphone.setAttribute('aria-pressed', String(listening));
        }
        if (cancel) cancel.hidden = !listening;
    }

    function startRecognition(form) {
        const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
        if (!Recognition) {
            setStatus(form, 'Voice search is not supported in this browser. You can type your search instead.', 'error');
            return;
        }
        if (activeRecognition) {
            if (activeForm !== form) {
                setStatus(form, 'Finish or cancel the current voice search first.', 'error');
            }
            return;
        }

        const recognition = new Recognition();
        const input = form.querySelector('input[name="search"]');
        const voiceSearchInput = form.querySelector('input[name="voice_search"]');
        const languageToggle = form.querySelector('.voice-language-toggle');
        let receivedFinalResult = false;
        let receivedError = false;

        recognition.lang = languageToggle ? languageToggle.dataset.language : 'en-IN';
        recognition.continuous = false;
        recognition.interimResults = true;
        recognition.maxAlternatives = 1;
        recognition.onstart = function () {
            activeRecognition = recognition;
            activeForm = form;
            setListening(form, true);
            setStatus(form, 'Listening… Speak now.', 'listening');
        };
        recognition.onresult = function (event) {
            let transcript = '';
            for (let index = event.resultIndex; index < event.results.length; index += 1) {
                if (event.results[index].isFinal) transcript += event.results[index][0].transcript;
            }
            if (!transcript.trim()) return;
            receivedFinalResult = true;
            if (input) {
                input.value = transcript.trim();
                input.setCustomValidity(
                    input.value.length > MAX_SEARCH_QUERY_LENGTH
                        ? 'Search query must be 200 characters or fewer.'
                        : ''
                );
            }
            if (voiceSearchInput) voiceSearchInput.value = '1';
            setStatus(
                form,
                input && input.value.length > MAX_SEARCH_QUERY_LENGTH
                    ? 'Speech recognized, but the query is too long. Shorten it before searching.'
                    : 'Speech recognized. Review or edit the text, then search.',
                input && input.value.length > MAX_SEARCH_QUERY_LENGTH ? 'error' : 'success'
            );
            setListening(form, false);
            recognition.stop();
        };
        recognition.onerror = function (event) {
            receivedError = true;
            const messages = {
                'not-allowed': 'Microphone permission was denied. Allow microphone access or type your search.',
                'service-not-allowed': 'Microphone access is unavailable. You can type your search instead.',
                'audio-capture': 'No microphone was found. Connect a microphone or type your search.',
                'no-speech': 'No speech was detected. Try again or type your search.',
                network: 'Voice recognition needs a network connection. You can type your search instead.'
            };
            setStatus(form, messages[event.error] || 'Voice recognition failed. Try again or type your search.', 'error');
        };
        recognition.onend = function () {
            setListening(form, false);
            if (activeRecognition === recognition) {
                activeRecognition = null;
                activeForm = null;
            }
            if (!receivedFinalResult && !receivedError && !form.dataset.voiceCancelled) {
                setStatus(form, 'No speech was detected. Try again or type your search.', 'error');
            }
            delete form.dataset.voiceCancelled;
        };

        setStatus(form, 'Requesting microphone access…', 'processing');
        activeRecognition = recognition;
        activeForm = form;
        try {
            recognition.start();
        } catch (error) {
            activeRecognition = null;
            activeForm = null;
            setListening(form, false);
            const message = error.name === 'NotAllowedError'
                ? 'Microphone permission was denied. Allow microphone access or type your search.'
                : 'Unable to start voice recognition. Check microphone access or type your search.';
            setStatus(form, message, 'error');
        }
    }

    document.addEventListener('click', function (event) {
        if (!(event.target instanceof Element)) return;

        const languageToggle = event.target.closest('.voice-language-toggle');
        if (languageToggle) {
            const form = languageToggle.closest('.voice-search-form');
            if (!form) return;
            const isHindi = languageToggle.dataset.language === 'hi-IN';
            languageToggle.dataset.language = isHindi ? 'en-IN' : 'hi-IN';
            languageToggle.textContent = isHindi ? 'EN' : 'हिं';
            languageToggle.setAttribute(
                'aria-label',
                isHindi
                    ? 'Voice search language: English (India). Click to switch to Hindi.'
                    : 'Voice search language: Hindi (India). Click to switch to English.'
            );
            setStatus(form, `Voice search language: ${isHindi ? 'English (India)' : 'Hindi (India)'}.`, 'info');
            return;
        }

        const microphone = event.target.closest('.voice-search-button');
        if (microphone) {
            const form = microphone.closest('.voice-search-form');
            if (form) startRecognition(form);
            return;
        }

        const cancel = event.target.closest('.voice-search-cancel');
        if (cancel) {
            const form = cancel.closest('.voice-search-form');
            if (!form || activeForm !== form || !activeRecognition) return;
            form.dataset.voiceCancelled = 'true';
            setStatus(form, 'Voice search cancelled.', 'info');
            activeRecognition.abort();
        }
    });

    document.addEventListener('input', function (event) {
        const input = event.target;
        if (!(input instanceof HTMLInputElement) || input.name !== 'search') return;
        input.setCustomValidity(
            input.value.length > MAX_SEARCH_QUERY_LENGTH
                ? 'Search query must be 200 characters or fewer.'
                : ''
        );
    });

    document.addEventListener('submit', function (event) {
        const form = event.target;
        if (!(form instanceof HTMLFormElement) || !form.matches('.voice-search-form')) return;
        const input = form.querySelector('input[name="search"]');
        if (input && input.value.length > MAX_SEARCH_QUERY_LENGTH) {
            event.preventDefault();
            setStatus(form, 'Search query must be 200 characters or fewer.', 'error');
            return;
        }
        if (form.dataset.voiceSubmitting === 'true') {
            event.preventDefault();
            return;
        }
        form.dataset.voiceSubmitting = 'true';
    }, true);
}());
