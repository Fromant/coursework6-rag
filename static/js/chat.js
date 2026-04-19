// Chat page JavaScript

const messagesContainer = document.getElementById('messages');
const messageInput = document.getElementById('messageInput');
const sendBtn = document.getElementById('sendBtn');
const stopBtn = document.getElementById('stopBtn');
const typingIndicator = document.getElementById('typingIndicator');
const welcomeScreen = document.getElementById('welcomeScreen');
const lightbox = document.getElementById('lightbox');
const lightboxImg = document.getElementById('lightboxImg');

let isProcessing = false;
let currentStreamId = null;
let currentBotMessageDiv = null;

// Initialize
messageInput.addEventListener('input', autoResizeTextarea);

function autoResizeTextarea() {
    messageInput.style.height = 'auto';
    messageInput.style.height = Math.min(messageInput.scrollHeight, 120) + 'px';
}

function handleKeyDown(e) {
    if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        sendMessage();
    }
}

function askSuggestion(text) {
    messageInput.value = text;
    sendMessage();
}

function openLightbox(pageNum) {
    lightboxImg.src = `/data/pages/page_${String(pageNum).padStart(4, '0')}.png`;
    lightbox.classList.add('active');
}

function closeLightbox() {
    lightbox.classList.remove('active');
}

lightbox.addEventListener('click', (e) => {
    if (e.target === lightbox) closeLightbox();
});

// Send message to API
async function sendMessage() {
    const message = messageInput.value.trim();
    if (!message || isProcessing) return;

    if (welcomeScreen) {
        welcomeScreen.style.display = 'none';
    }

    addMessage('user', message);
    messageInput.value = '';
    messageInput.style.height = 'auto';

    isProcessing = true;
    sendBtn.style.display = 'none';
    stopBtn.style.display = 'flex';
    typingIndicator.classList.add('visible');

    currentBotMessageDiv = createBotMessageDiv();
    let fullResponse = '';
    let contextSections = [];
    let model = 'unknown';
    let generationTime = 0;
    let retrieveTime = 0;
    let inputTokens = 0;
    let outputTokens = 0;

    try {
        const response = await fetch('/api/chat/stream', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({message, top_k: 5})
        });

        if (!response.ok) {
            throw new Error(`HTTP error: ${response.status}`);
        }

        currentStreamId = response.headers.get('X-Stream-ID');

        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';

        while (true) {
            const {done, value} = await reader.read();
            if (done) break;

            buffer += decoder.decode(value, {stream: true});
            const lines = buffer.split('\n');
            buffer = lines.pop() || '';

            for (const line of lines) {
                if (!line.startsWith('data: ')) continue;
                const data = line.slice(6);

                if (data.startsWith('[META]')) {
                    try {
                        const meta = JSON.parse(data.slice(6));
                        contextSections = meta.context_sections || [];
                        model = meta.model || 'unknown';
                        updateBotMessage(currentBotMessageDiv, fullResponse, contextSections, model);
                    } catch (e) {
                        console.error('Meta parse error:', e);
                    }
                    continue;
                }

                if (data.startsWith('[DONE]')) {
                    try {
                        const meta = JSON.parse(data.slice(6));
                        contextSections = meta.context_sections || contextSections;
                        model = meta.model || model;
                        generationTime = meta.generation_time || 0;
                        retrieveTime = meta.retrieve_time || 0;
                        inputTokens = meta.input_tokens || 0;
                        outputTokens = meta.output_tokens || 0;
                    } catch (e) {
                        console.error('Done parse error:', e);
                    }
                    continue;
                }

                typingIndicator.classList.remove('visible');
                fullResponse += data;
                outputTokens++;
                updateBotMessage(currentBotMessageDiv, fullResponse, contextSections, model);
            }
        }

        finalizeBotMessage(currentBotMessageDiv, fullResponse, contextSections, model, generationTime, retrieveTime, inputTokens, outputTokens);

    } catch (error) {
        console.error('Chat error:', error);
        typingIndicator.classList.remove('visible');
        if (currentBotMessageDiv) {
            currentBotMessageDiv.remove();
        }
        addMessage('bot', 'Произошла ошибка при обработке запроса. Попробуйте ещё раз.');
    } finally {
        isProcessing = false;
        currentStreamId = null;
        currentBotMessageDiv = null;
        sendBtn.style.display = 'flex';
        stopBtn.style.display = 'none';
        messageInput.focus();
    }
}

async function stopGeneration() {
    if (!currentStreamId) return;

    try {
        await fetch(`/api/chat/stream/${currentStreamId}`, {method: 'DELETE'});
    } catch (e) {
        console.error('Stop error:', e);
    }

    isProcessing = false;
    currentStreamId = null;
    sendBtn.style.display = 'flex';
    stopBtn.style.display = 'none';
    typingIndicator.classList.remove('visible');
}

function createBotMessageDiv() {
    const div = document.createElement('div');
    div.className = 'message bot';

    const avatar = document.createElement('div');
    avatar.className = 'avatar';
    avatar.textContent = '📖';

    const contentDiv = document.createElement('div');
    contentDiv.className = 'message-content';

    div.appendChild(avatar);
    div.appendChild(contentDiv);
    messagesContainer.appendChild(div);
    scrollToBottom();

    return contentDiv;
}

function renderContextSections(contextSections) {
    if (!contextSections || contextSections.length === 0) return '';
    let html = '<div class="context-sections">';
    html += '<h5>📚 Источники:</h5>';
    contextSections.forEach(sec => {
        const keywords = sec.keywords ? sec.keywords.slice(0, 3).join(', ') : '';
        const keywordHint = keywords ? ` (${keywords})` : '';
        html += `<div class="context-section-item" onclick="openInSection(${sec.page})" title="Открыть страницу ${sec.page}">`;
        html += `§${sec.section_num}: ${sec.title}${keywordHint}`;
        html += `</div>`;
    });
    html += '</div>';
    return html;
}

function renderStats(model, genTime, retrieveTime, inputTokens, outputTokens) {
    if (!model) return '';
    let parts = [];
    if (model === 'fallback') {
        parts.push('Режим поиска');
    } else {
        parts.push(model);
    }
    if (genTime > 0) {
        parts.push(`${genTime}с`);
    }
    if (retrieveTime > 0) {
        parts.push(`поиск: ${retrieveTime}с`);
    }
    if (inputTokens > 0) {
        parts.push(`вход: ~${inputTokens} ток`);
    }
    if (outputTokens > 0) {
        parts.push(`выход: ${outputTokens} ток`);
    }
    return `<div class="model-info">${parts.join(' · ')}</div>`;
}

// During streaming: just escape HTML and preserve newlines
function updateBotMessage(contentDiv, text, contextSections, model) {
    let html = escapeHtml(text);
    html = html.replace(/\n/g, '<br>');
    contentDiv.innerHTML = html + renderContextSections(contextSections);
    renderMathInMessage(contentDiv);
    scrollToBottom();
}

// At the end: full formatting
function finalizeBotMessage(contentDiv, text, contextSections, model, genTime, retrieveTime, inputTokens, outputTokens) {
    contentDiv.innerHTML = formatText(text) + renderContextSections(contextSections) + renderStats(model, genTime, retrieveTime, inputTokens, outputTokens);
    renderMathInMessage(contentDiv);
    scrollToBottom();
}

function addMessage(type, content) {
    const messageDiv = document.createElement('div');
    messageDiv.className = `message ${type}`;

    const avatar = document.createElement('div');
    avatar.className = 'avatar';
    avatar.textContent = type === 'user' ? '👤' : '📖';

    const contentDiv = document.createElement('div');
    contentDiv.className = 'message-content';
    contentDiv.innerHTML = formatText(content);

    messageDiv.appendChild(avatar);
    messageDiv.appendChild(contentDiv);
    messagesContainer.appendChild(messageDiv);

    renderMathInMessage(contentDiv);
    scrollToBottom();
}

// Full text formatter
function formatText(text) {
    if (!text) return '';
    
    // Step 1: Insert newlines before list markers, but NOT inside bold (**...**)**
    // Only insert before * that is NOT part of ** (bold)
    // Use negative lookbehind and lookahead to avoid matching **
    text = text.replace(/(?<!\*)\*(\s+)(?!\*)/g, '\n*$1');
    
    // Insert newlines before numbered lists
    text = text.replace(/([^\d\n])(\d+\.\s+)/g, '$1\n$2');
    
    // Step 2: Split by newlines
    const lines = text.split('\n');
    const result = [];
    let inList = false;
    let listType = null;
    let currentParagraph = [];
    
    for (let i = 0; i < lines.length; i++) {
        const line = lines[i];
        const processed = processLine(line);
        
        if (processed.type === 'numbered-list-item') {
            if (currentParagraph.length > 0) {
                result.push(`<p>${processInlineFormatting(currentParagraph.join(' '))}</p>`);
                currentParagraph = [];
            }
            if (inList && listType === 'bullet') {
                result.push('</ul>');
                inList = false;
            }
            if (!inList || listType !== 'numbered') {
                result.push('<ol>');
                inList = true;
                listType = 'numbered';
            }
            result.push(`<li>${processInlineFormatting(processed.content)}</li>`);
        } else if (processed.type === 'bullet-list-item') {
            if (currentParagraph.length > 0) {
                result.push(`<p>${processInlineFormatting(currentParagraph.join(' '))}</p>`);
                currentParagraph = [];
            }
            if (inList && listType === 'numbered') {
                result.push('</ol>');
                inList = false;
            }
            if (!inList || listType !== 'bullet') {
                result.push('<ul>');
                inList = true;
                listType = 'bullet';
            }
            result.push(`<li>${processInlineFormatting(processed.content)}</li>`);
        } else if (processed.type === 'empty') {
            if (inList) {
                if (listType === 'numbered') result.push('</ol>');
                else result.push('</ul>');
                inList = false;
                listType = null;
            }
            if (currentParagraph.length > 0) {
                result.push(`<p>${processInlineFormatting(currentParagraph.join(' '))}</p>`);
                currentParagraph = [];
            }
        } else {
            if (inList) {
                if (listType === 'numbered') result.push('</ol>');
                else result.push('</ul>');
                inList = false;
                listType = null;
            }
            currentParagraph.push(processed.content);
        }
    }
    
    if (inList) {
        if (listType === 'numbered') result.push('</ol>');
        else result.push('</ul>');
    }
    if (currentParagraph.length > 0) {
        result.push(`<p>${processInlineFormatting(currentParagraph.join(' '))}</p>`);
    }
    
    return result.join('') || `<p>${escapeHtml(text)}</p>`;
}

function processLine(line) {
    const trimmed = line.trim();
    
    if (trimmed === '') {
        return { type: 'empty', content: '' };
    }
    
    // Check for numbered list
    const numberedMatch = trimmed.match(/^(\d+)\.\s+(.*)/);
    if (numberedMatch) {
        return { type: 'numbered-list-item', content: numberedMatch[2] };
    }
    
    // Check for bullet list: * or - followed by space(s)
    // But NOT if it's ** (bold marker)
    if (trimmed.length >= 2 && trimmed[0] === '*' && trimmed[1] !== '*') {
        // Single asterisk followed by non-asterisk
        if (trimmed.length > 1 && trimmed[1] === ' ') {
            return { type: 'bullet-list-item', content: trimmed.slice(2).trim() };
        }
    }
    
    // Also check for dash
    if (trimmed.length >= 2 && trimmed[0] === '-' && trimmed[1] === ' ') {
        return { type: 'bullet-list-item', content: trimmed.slice(2).trim() };
    }
    
    return { type: 'text', content: trimmed };
}

// Character-by-character inline formatter
function processInlineFormatting(text) {
    if (!text) return '';
    
    let result = '';
    let i = 0;
    const len = text.length;
    
    let inBold = false;
    let inItalic = false;
    let inMathDisplay = false;
    let inMathInline = false;
    let mathBuffer = '';
    
    while (i < len) {
        const c = text[i];
        const next = i + 1 < len ? text[i + 1] : '';
        
        // Math mode has highest priority
        if (inMathDisplay) {
            mathBuffer += c;
            if (c === '$' && next === '$') {
                mathBuffer += '$';
                result += mathBuffer;
                mathBuffer = '';
                inMathDisplay = false;
                i += 2;
                continue;
            }
            i++;
            continue;
        }
        
        if (inMathInline) {
            mathBuffer += c;
            if (c === '$' && (i === 0 || text[i-1] !== '$')) {
                result += mathBuffer;
                mathBuffer = '';
                inMathInline = false;
                i++;
                continue;
            }
            i++;
            continue;
        }
        
        // Check for display math start $$
        if (c === '$' && next === '$') {
            mathBuffer = '$$';
            inMathDisplay = true;
            i += 2;
            continue;
        }
        
        // Check for inline math start $
        if (c === '$') {
            mathBuffer = '$';
            inMathInline = true;
            i++;
            continue;
        }
        
        // Handle bold **
        if (c === '*' && next === '*') {
            if (inBold) {
                result += '</strong>';
                inBold = false;
            } else if (!inItalic) {
                result += '<strong>';
                inBold = true;
            } else {
                result += '**';
            }
            i += 2;
            continue;
        }
        
        // Handle single * for italic
        if (c === '*') {
            if (next === ' ') {
                result += '*';
                i++;
                continue;
            }
            
            if (!inItalic && !inBold) {
                result += '<em>';
                inItalic = true;
                i++;
                continue;
            } else if (inItalic) {
                result += '</em>';
                inItalic = false;
                i++;
                continue;
            } else {
                result += '*';
                i++;
                continue;
            }
        }
        
        // Regular character - escape HTML
        if (c === '&') result += '&amp;';
        else if (c === '<') result += '&lt;';
        else if (c === '>') result += '&gt;';
        else result += c;
        
        i++;
    }
    
    // Close any unclosed tags
    if (inMathDisplay) result += mathBuffer;
    else if (inMathInline) result += mathBuffer;
    if (inBold) result += '</strong>';
    if (inItalic) result += '</em>';
    
    return result;
}

function renderMathInMessage(element) {
    if (typeof renderMathInElement === 'function') {
        try {
            renderMathInElement(element, {
                delimiters: [
                    {left: '$$', right: '$$', display: true},
                    {left: '$', right: '$', display: false}
                ],
                throwOnError: false,
                strict: false
            });
        } catch (e) {
            console.warn('Math rendering error:', e);
        }
    }
}

function escapeHtml(str) {
    if (!str) return '';
    return str.replace(/&/g, '&amp;')
              .replace(/</g, '&lt;')
              .replace(/>/g, '&gt;');
}

function scrollToBottom() {
    messagesContainer.scrollTop = messagesContainer.scrollHeight;
}

function openInSection(mainPage) {
    window.open(`/?page=${mainPage}`, '_blank');
}

document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') closeLightbox();
});