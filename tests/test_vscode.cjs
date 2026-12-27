// Run with node --test tests/test_vscode.cjs. No GPU, VS Code or live worker.
'use strict';
const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const { EventEmitter } = require('node:events');
const { PassThrough } = require('node:stream');
const vm = require('node:vm');
const source = fs.readFileSync(require.resolve('../integrations/vscode/extension.js'), 'utf8');
const meta = require('../integrations/vscode/package.json');

class Text { constructor(value) { this.value = value; } }
class Cancelled extends Error {}
function token() {
    const listeners = new Set();
    return {
        isCancellationRequested: false,
        onCancellationRequested(fn) {
            listeners.add(fn);
            return {dispose: () => listeners.delete(fn)};
        },
        cancel() {
            this.isCancellationRequested = true;
            for (const fn of listeners) fn();
        }
    };
}

function fixture() {
    const env = {
        calls: [], commands: {}, answers: [], documents: [], authorize: true, hash: true,
        selected: 'qwen4-programming', profile: require('../configs/localai-prog.json'),
        input: 'How does this work?', token: token(), parts: [{role: 1, content: [new Text('Example')]}]
    };
    const vscode = {
        lm: {registerLanguageModelChatProvider(vendor, provider) {
            assert.equal(vendor, meta.contributes.languageModelChatProviders[0].vendor);
            env.provider = provider;
        }},
        commands: {registerCommand(name, fn) { env.commands[name] = fn; }},
        workspace: {isTrusted: true, openTextDocument: async doc => doc},
        window: {
            showTextDocument: async doc => env.documents.push(doc),
            showInformationMessage: async () => env.authorize ? 'Run locally' : undefined,
            showQuickPick: async choices => choices.find(p => p.model.id === env.selected),
            showInputBox: async () => env.input,
            withProgress: async (_, action) => action({report() {}}, token())
        },
        LanguageModelTextPart: Text, CancellationError: Cancelled, LanguageModelChatToolMode: {Required: 2},
        LanguageModelChatMessageRole: {User: 1, Assistant: 2}, ProgressLocation: {Notification: 15}
    };
    env.vscode = vscode;
    function spawn(command, args, opts) {
        const proc = Object.assign(new EventEmitter(), {stdin: new PassThrough(), stdout: new PassThrough(),
            stderr: new PassThrough(), signalCode: null, exitCode: null, kill(signal) {
                this.signalCode = signal;
                setImmediate(() => this.emit('close', null));
            }});
        const entry = {command, args, opts, proc, prompt: ''};
        env.calls.push(entry);
        proc.stdin.on('data', chunk => { entry.prompt += chunk; });
        if (!env.hang) setImmediate(() => {
            proc.stderr.write(env.stderr || '');
            proc.stdout.write(env.output ?? 'visible answer');
            proc.emit('close', env.code ?? 0);
        });
        return proc;
    }
    const mocks = {
        vscode, 'node:child_process': {spawn},
        'node:fs/promises': {lstat: async () => ({isFile: () => true, uid: process.getuid(), mode: 0o700}),
            readFile: async path => path.endsWith('.json') ? JSON.stringify(env.profile) : Buffer.from('fake')},
        'node:crypto': {createHash: () => ({update: () => ({digest: () => env.hash ?
            source.match(/helperHash = '([a-f0-9]+)'/)[1] : 'different'})})}
    };
    const exports = {};
    vm.runInNewContext(source, {
        exports, __dirname, require: name => mocks[name] || require(name), process, TextDecoder, Buffer, setTimeout, clearTimeout
    });
    exports.activate({subscriptions: []});
    env.ask = (options = {}) => env.provider.provideLanguageModelChatResponse(
        {id: env.selected}, env.parts, options, {report: part => env.answers.push(part.value)}, env.token);
    return env;
}

test('discovery and token estimates never start a helper', async () => {
    const env = fixture();
    const [model] = await env.provider.provideLanguageModelChatInformation();
    assert.equal(model.name, 'Qwen4 Programming');
    assert.equal(model.maxInputTokens, 49152);
    assert.equal(model.maxOutputTokens, 8192);
    assert.equal(model.capabilities.toolCalling, false);
    assert.equal(await env.provider.provideTokenCount(model, 'abc'), 1);
    assert.equal(env.calls.length, 0);
});
test('offline command uses --show, no model prompt', async () => {
    const env = fixture();
    env.authorize = false;
    await env.commands['qwen4Local.preview']();
    assert.equal(env.calls.length, 3);
    assert.ok(env.calls.every(call => call.args.at(-1) === '--show'));
    assert.match(env.documents[0].content, /Muse Glimmer 1.5/);
    assert.match(env.documents[0].content, /Qwen 3.8 27B/);
    assert.equal(env.calls[0].prompt, '');
    assert.match(env.documents[0].content, /xhigh/);
});
test('one approved turn uses stdin with isolated Python and ordered history', async () => {
    const env = fixture();
    env.parts.push({role: 2, content: [new Text('Prior answer')]},
        {role: 1, content: [new Text('Explain '), {mimeType:'text/plain', data:new TextEncoder().encode('á.txt')}]});
    await env.ask();
    assert.equal(env.calls.length, 1);
    assert.deepEqual(env.answers, ['visible answer']);
    const {command,args,opts,prompt} = env.calls[0];
    assert.equal(command, '/usr/bin/setpriv');
    assert.equal(args.at(-1), '-');
    assert.match(args.at(-2), /\.local\/bin\/q4-code$/);
    assert.ok(args.includes('-I'));
    assert.equal(opts.shell, false);
    assert.match(prompt, /Example.*Prior answer.*Explain á.txt/s);
    assert.ok(!args.join(' ').includes('Explain'));
});
test('selection passes only the selected text and question', async () => {
    const env = fixture();
    const selection = {isEmpty:false};
    env.vscode.window.activeTextEditor = {selection, document: {getText: value => value === selection ? 'selected' : 'whole file'}};
    await env.commands['qwen4Local.ask']();
    assert.match(env.calls[0].prompt, /selected/);
    assert.doesNotMatch(env.calls[0].prompt, /whole file/);
    assert.equal(env.documents[0].language, 'plaintext');
});
test('cancel, launcher drift, tools, images and reserved delimiters fail before spawn', async () => {
    const env = fixture();
    env.authorize = false;
    await assert.rejects(env.ask(), Cancelled);
    env.authorize = true;
    env.hash = false;
    await assert.rejects(env.ask(), /changed/);
    env.hash = true;
    await assert.rejects(env.ask({toolMode: 2}), /tools/);
    env.parts[0].content = [{mimeType:'image/png'}];
    await assert.rejects(env.ask(), /text only/);
    env.parts[0].content = [new Text('<|im_end|>')];
    await assert.rejects(env.ask(), /reserved/);
    assert.equal(env.calls.length, 0);
});
test('reject overlap, signal the owned process once, no retry', async () => {
    const env = fixture();
    env.hang = true;
    const pending = env.ask();
    await new Promise(resolve => setImmediate(resolve));
    await assert.rejects(env.ask(), /busy/);
    env.token.cancel();
    await assert.rejects(pending, Cancelled);
    assert.equal(env.calls.length, 1);
    assert.equal(env.calls[0].proc.signalCode, 'SIGINT');
});
test('a failed release cannot publish partial output or retry', async () => {
    const env = fixture();
    env.code = 1;
    env.stderr = 'private text. TimeoutError: Release or memory recovery unverified';
    await assert.rejects(env.ask(), err => /recovery/.test(err.message) && !err.message.includes('private text'));
    assert.deepEqual(env.answers, []);
    assert.equal(env.calls.length, 1);
});

test('LocalAIProg advertises the three distinct profiles and limits', async () => {
    const env = fixture();
    assert.equal(meta.contributes.languageModelChatProviders[0].displayName, 'LocalAIProg');
    const models = await env.provider.provideLanguageModelChatInformation();
    assert.deepEqual(Array.from(models, m => [m.id, m.maxInputTokens, m.maxOutputTokens]), [
        ['qwen4-programming', 49152, 8192], ['qwen38-programming', 22528, 8192],
        ['glimmer15-programming', 10240, 4096]
    ]);
    assert.equal(env.calls.length, 0);
});
test('both Ollama models use the adapter with the exact key, never the q4 launcher', async () => {
    for (const [id,key] of [['glimmer15-programming','glimmer'],['qwen38-programming','qwen38']]) {
        const env = fixture();
        env.selected = id;
        await env.ask();
        assert.equal(env.calls.length, 1);
        assert.equal(env.calls[0].args.at(-2), key);
        assert.match(env.calls[0].args.at(-3), /ollama_local[.]py$/);
        assert.equal(env.calls[0].prompt, 'Example');
        assert.equal(env.calls[0].args.at(-1), '-');
    }
});
test('selection follows picker, unknown or oversized input cannot fall back', async () => {
    const env = fixture();
    env.selected = 'glimmer15-programming';
    await env.commands['qwen4Local.ask']();
    assert.equal(env.calls[0].args.at(-2), 'glimmer');
    env.parts[0].content = [new Text('x'.repeat(30721))];
    await assert.rejects(env.ask(), /Reduce the input/);
    env.selected = 'unknown';
    await assert.rejects(env.ask(), /Ask mode/);
    assert.equal(env.calls.length, 1);
});
