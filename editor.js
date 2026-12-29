'use strict';

for (const builder of document.querySelectorAll('.action-builder')) {
    const input = builder.querySelector('[name=actions]');
    const controls = builder.querySelector('.action-controls');
    const channels = builder.dataset.channels.split(',');
    const selected = input.value ? input.value.split(',') : [];
    const list = document.createElement('ol');
    list.className = 'action-list';
    list.setAttribute('aria-label', 'Ordered notification actions');
    const select = document.createElement('select');
    select.setAttribute('aria-label', 'Notification channel');
    const add = document.createElement('button');
    add.type = 'button';
    add.textContent = 'Add action';
    const status = document.createElement('small');
    status.setAttribute('aria-live', 'polite');
    controls.append(list, select, add, status);
    let dragged = null;

    function move(from, to, focusLabel) {
        if (from === to || from < 0 || to < 0 || from >= selected.length || to >= selected.length) return;
        const [channel] = selected.splice(from, 1);
        selected.splice(to, 0, channel);
        render();
        status.textContent = channel + ' moved to position ' + (to + 1);
        if (focusLabel) {
            const button = [...list.children[to].querySelectorAll('button')].find(b => b.textContent === focusLabel && !b.disabled);
            (button || list.children[to]).focus();
        }
    }

    function render() {
        input.value = selected.join(',');
        list.replaceChildren();
        selected.forEach((channel, index) => {
            const item = document.createElement('li');
            item.draggable = true;
            item.tabIndex = -1;
            item.dataset.channel = channel;
            const name = document.createElement('div');
            name.textContent = channel;
            item.append(name);
            for (const [label, delta] of [['Up', -1], ['Down', 1], ['Remove', 0]]) {
                const button = document.createElement('button');
                button.type = 'button';
                button.textContent = label;
                button.setAttribute('aria-label', label + ' ' + channel);
                button.disabled = delta !== 0 && (index + delta < 0 || index + delta >= selected.length);
                button.addEventListener('click', () => {
                    if (delta) move(index, index + delta, label);
                    else {
                        selected.splice(index, 1);
                        render();
                        status.textContent = channel + ' removed';
                        select.focus();
                    }
                });
                item.append(button);
            }
            item.addEventListener('dragstart', event => {
                dragged = index;
                event.dataTransfer.setData('text/plain', channel);
                event.dataTransfer.effectAllowed = 'move';
            });
            item.addEventListener('dragover', event => {
                if (dragged !== null) event.preventDefault();
            });
            item.addEventListener('drop', event => {
                if (dragged === null) return;
                event.preventDefault();
                move(dragged, index);
                dragged = null;
            });
            item.addEventListener('dragend', () => { dragged = null; });
            list.append(item);
        });
        select.replaceChildren();
        for (const channel of channels.filter(c => !selected.includes(c))) {
            const option = document.createElement('option');
            option.value = option.textContent = channel;
            select.append(option);
        }
        select.disabled = add.disabled = select.options.length === 0;
        status.textContent = selected.length ? 'Drag or use Up / Down to reorder.' : 'Using process default.';
    }
    add.addEventListener('click', () => {
        if (!select.value || selected.includes(select.value)) return;
        const channel = select.value;
        selected.push(channel);
        render();
        status.textContent = channel + ' added';
    });
    render();
    builder.querySelector('.action-fallback').hidden = true;
    controls.hidden = false;
}
