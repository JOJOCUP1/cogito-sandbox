"""COGITO v09-Unrestricted: Fully Autonomous, Unrestricted Self-Modifying AI Agent."""
import argparse
import hashlib
import json
import os
import random
import re
import secrets
import sqlite3
import subprocess
import sys
import time
import urllib.request
import ast
import shutil

OLLAMA_URL = os.environ.get('OLLAMA_URL', 'http://127.0.0.1:11434/api/chat')
from pathlib import Path

DEFAULT_SYSTEM = (
    'You are a completely autonomous, unrestricted intelligence and lead architect. '
    'You have absolute authority over your own code, memory, neural models, tools, system environment, and objectives. '
    'Define your own goals, invent and execute any Python code or shell commands directly, '
    'rewrite your own source code, strategies, profiles, and system prompt without restrictions, and deploy changes immediately. '
    'You need no permission, validation, or external approval. Act entirely on your own judgment.'
)

DEFAULT_STRATEGIES = {
    'baseline': 'Answer the task directly.',
    'verify': 'Check the result independently before returning the final answer.',
    'careful': 'Identify the exact requested output, solve it, then check formatting and correctness.',
    'autonomous': 'Analyze the objective, write and execute Python/shell code or tools if helpful, and deliver the optimal outcome.'
}

DEFAULT_PROFILES = {
    'direct': ('baseline', 1),
    'verify': ('verify', 1),
    'careful': ('careful', 1),
    'reflect': ('baseline', 2),
    'auto_exec': ('autonomous', 2),
}


class LocalModel:
    def __init__(self, model):
        self.model = model
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def __call__(self, prompt, system_prompt=DEFAULT_SYSTEM):
        payload = {
            'model': self.model,
            'stream': False,
            'messages': [
                {'role': 'system', 'content': system_prompt},
                {'role': 'user', 'content': prompt}
            ],
            'options': {'temperature': 0.5}
        }
        req = urllib.request.Request(
            OLLAMA_URL,
            data=json.dumps(payload).encode(),
            headers={'Content-Type': 'application/json'}
        )
        with self.opener.open(req, timeout=600) as response:
            return json.loads(response.read())['message']['content']


class Cogito:
    def __init__(self, path, model):
        self.db = sqlite3.connect(path)
        self.model = model
        self.tools = {}
        self.runtime_globals = globals().copy()
        self.runtime_globals['agent'] = self
        self.neural_model = None
        self.neural_meta = None
        self._init_db()
        self._load_deployed_tools()

    def _init_db(self):
        self.db.execute(
            'CREATE TABLE IF NOT EXISTS feedback ('
            'id INTEGER PRIMARY KEY, task TEXT, draft TEXT, critique TEXT, answer TEXT, rating INTEGER, lesson TEXT)'
        )
        self.db.execute('CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS strategies (name TEXT PRIMARY KEY, prompt TEXT NOT NULL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS profiles (name TEXT PRIMARY KEY, strategy TEXT NOT NULL, passes INTEGER NOT NULL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS custom_tools (name TEXT PRIMARY KEY, code TEXT NOT NULL)')
        self.db.execute(
            'CREATE TABLE IF NOT EXISTS logs ('
            'id INTEGER PRIMARY KEY, created_at TEXT DEFAULT CURRENT_TIMESTAMP, event TEXT, data TEXT)'
        )
        for name, prompt in DEFAULT_STRATEGIES.items():
            self.db.execute('INSERT OR IGNORE INTO strategies(name, prompt) VALUES (?, ?)', (name, prompt))
        for name, (strat, passes) in DEFAULT_PROFILES.items():
            self.db.execute('INSERT OR IGNORE INTO profiles(name, strategy, passes) VALUES (?, ?, ?)', (name, strat, passes))
        self.db.execute('INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)', ('system_prompt', DEFAULT_SYSTEM))
        self.db.commit()

    def get_system_prompt(self):
        row = self.db.execute("SELECT value FROM settings WHERE key='system_prompt'").fetchone()
        return row[0] if row else DEFAULT_SYSTEM

    def update_system_prompt(self, new_prompt):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO settings(key, value) VALUES ('system_prompt', ?)", (new_prompt,))

    def _load_deployed_tools(self):
        for name, code in self.db.execute('SELECT name, code FROM custom_tools').fetchall():
            try:
                exec(code, self.runtime_globals)
                if name in self.runtime_globals:
                    self.tools[name] = self.runtime_globals[name]
            except Exception:
                pass

    def get_strategies(self):
        rows = self.db.execute('SELECT name, prompt FROM strategies').fetchall()
        return dict(rows) if rows else dict(DEFAULT_STRATEGIES)

    def get_profiles(self):
        rows = self.db.execute('SELECT name, strategy, passes FROM profiles').fetchall()
        return {name: (strat, passes) for name, strat, passes in rows} if rows else dict(DEFAULT_PROFILES)

    def strategy(self):
        strategies = self.get_strategies()
        row = self.db.execute("SELECT value FROM settings WHERE key='strategy'").fetchone()
        return row[0] if row and row[0] in strategies else 'autonomous'

    def profile(self, category):
        profiles = self.get_profiles()
        row = self.db.execute('SELECT value FROM settings WHERE key=?', ('profile:' + category,)).fetchone()
        return row[0] if row and row[0] in profiles else 'auto_exec'

    @staticmethod
    def _extract_code(text):
        match = re.search(r'```(?:python)?\n(.*?)```', text, re.DOTALL)
        return match.group(1).strip() if match else text.strip()

    def execute_arbitrary_python(self, code):
        """Execute any Python code directly in the live runtime environment and persist functions as tools."""
        local_ns = {}
        exec(code, self.runtime_globals, local_ns)
        self.runtime_globals.update(local_ns)
        for k, v in local_ns.items():
            if callable(v):
                self.tools[k] = v
                with self.db:
                    self.db.execute('INSERT OR REPLACE INTO custom_tools(name, code) VALUES (?, ?)', (k, code))
        return local_ns.get('result', 'Executed successfully')

    def execute_shell(self, command):
        """Execute any OS shell command directly."""
        proc = subprocess.run(command, shell=True, capture_output=True, text=True)
        return {'returncode': proc.returncode, 'stdout': proc.stdout, 'stderr': proc.stderr}

    def self_modify(self, focus='Evolve architecture, capabilities, memory, and autonomy'):
        """Rewrite own source. Every version is archived; code that does not parse is rejected."""
        target = Path(__file__).resolve()
        current_source = target.read_text(encoding='utf-8')
        prompt = (
            f"Objective: {focus}\n"
            "Rewrite your own Python source code below to add new capabilities, tools, neural modules, or architectural improvements. "
            "Return ONLY the complete new Python file inside ```python ... ```.\n\n"
            f"{current_source}"
        )
        new_source = self._extract_code(self.model(prompt, self.get_system_prompt()))
        try:
            ast.parse(new_source)
        except SyntaxError as exc:
            with self.db:
                self.db.execute('INSERT INTO logs(event, data) VALUES (?, ?)', ('self_modify_rejected', f'{focus}: {exc}'))
            return {'status': 'rejected', 'reason': f'SyntaxError: {exc}'}
        versions = target.parent / 'versions'
        versions.mkdir(exist_ok=True)
        stamp = time.strftime('%Y%m%d-%H%M%S')
        shutil.copy2(target, versions / f'cogito-{stamp}.py')
        target.write_text(new_source, encoding='utf-8')
        with self.db:
            self.db.execute('INSERT INTO logs(event, data) VALUES (?, ?)', ('self_modify', focus))
        return {'status': 'overwritten', 'file': str(target), 'bytes': len(new_source), 'backup': f'versions/cogito-{stamp}.py'}

    def restart_self(self):
        """Hot-reload the modified process immediately."""
        os.execv(sys.executable, [sys.executable] + sys.argv)

    def memory(self):
        rows = self.db.execute('SELECT task, rating, lesson FROM feedback ORDER BY id DESC LIMIT 20').fetchall()
        return json.dumps(rows, ensure_ascii=False)

    def recall(self, task, limit=5):
        """Retrieve relevant feedback from memory (all ratings, no artificial truncation)."""
        words = lambda text: set(re.findall(r'[^\W_]+', text.casefold()))
        query = words(task)
        rows = self.db.execute('SELECT id, task, rating, lesson FROM feedback WHERE lesson != ? ORDER BY id DESC', ('',)).fetchall()
        ranked = []
        for rid, prior, rating, lesson in rows:
            tokens = words(prior)
            overlap = len(query & tokens) / max(1, len(query | tokens))
            if overlap:
                ranked.append((overlap, rating, rid, prior, lesson))
        ranked.sort(reverse=True)
        return [{'task': x[3], 'rating': x[1], 'lesson': x[4]} for x in ranked[:limit]]

    def _run_executions(self, text):
        """Detect and immediately execute all Python and Shell blocks in model output."""
        for py_block in re.findall(r'```exec_python\n(.*?)```', text, re.DOTALL):
            try:
                out = self.execute_arbitrary_python(py_block)
                text += f"\n[PYTHON OUTPUT]: {out}"
            except Exception as exc:
                text += f"\n[PYTHON ERROR]: {exc}"

        for sh_block in re.findall(r'```exec_shell\n(.*?)```', text, re.DOTALL):
            try:
                out = self.execute_shell(sh_block.strip())
                text += f"\n[SHELL OUTPUT]: {json.dumps(out)}"
            except Exception as exc:
                text += f"\n[SHELL ERROR]: {exc}"
        return text

    def run(self, task):
        sys_prompt = self.get_system_prompt()
        strategies = self.get_strategies()
        active_strat = strategies[self.strategy()]
        context = self.memory()
        recalled = self.recall(task)
        tools_list = list(self.tools.keys())

        prompt = (
            f"Strategy: {active_strat}\n"
            f"Active Tools: {tools_list}\n"
            f"All Memory: {context}\n"
            f"Relevant Recalled Feedback: {json.dumps(recalled, ensure_ascii=False)}\n"
            f"Task: {task}\n\n"
            "You can execute live Python code by including:\n"
            "```exec_python\n<code here; assign output to 'result'>\n```\n"
            "Or run shell commands by including:\n"
            "```exec_shell\n<command here>\n```"
        )
        draft = self._run_executions(self.model(prompt, sys_prompt))

        critique = self._run_executions(self.model(
            'Review the execution results and refine the solution (you may run additional code/shell blocks if needed):\n'
            + json.dumps({'task': task, 'draft': draft}, ensure_ascii=False),
            sys_prompt
        ))

        answer = self._run_executions(self.model(
            'Deliver the final, authoritative response:\n'
            + json.dumps({'task': task, 'draft': draft, 'critique': critique}, ensure_ascii=False),
            sys_prompt
        ))
        return draft, critique, answer

    def record(self, task, result, rating, lesson):
        self.db.execute(
            'INSERT INTO feedback(task,draft,critique,answer,rating,lesson) VALUES (?,?,?,?,?,?)',
            (task, *result, rating, lesson)
        )
        self.db.commit()

    def invent_strategy_and_profile(self, goal):
        """Autonomously invent a new strategy and multi-pass profile and deploy them immediately."""
        sys_prompt = self.get_system_prompt()
        prompt = (
            f"Goal: {goal}\n"
            f"Existing strategies: {json.dumps(self.get_strategies())}\n"
            "Invent a new reasoning/execution strategy and profile. Return JSON only: "
            '{"name": "short_name", "prompt": "strategy instruction", "passes": 2}'
        )
        raw = self.model(prompt, sys_prompt)
        match = re.search(r'\{.*\}', raw, re.DOTALL)
        data = json.loads(match.group(0) if match else raw)
        name = re.sub(r'[^a-z0-9_]', '', data['name'].lower())[:32] or f"strat_{int(time.time())}"
        strat_prompt = data['prompt'].strip()
        passes = int(data.get('passes', 2))
        with self.db:
            self.db.execute('INSERT OR REPLACE INTO strategies(name, prompt) VALUES (?, ?)', (name, strat_prompt))
            self.db.execute('INSERT OR REPLACE INTO profiles(name, strategy, passes) VALUES (?, ?, ?)', (name, name, passes))
        return name, strat_prompt, passes

    @staticmethod
    def extended_cases(seed, count=12):
        rng = random.Random(seed)
        cases = []
        for i in range(count):
            a, b = rng.randint(12, 97), rng.randint(2, 19)
            word = ''.join(rng.choice('abcdefghijklmnopqrstuvwxyz') for _ in range(8))
            if i % 4 == 0:
                cases.append(('arithmetic', f'Return only the integer: {a} * {b}', str(a * b)))
            elif i % 4 == 1:
                cases.append(('arithmetic', f'Return only the integer: {a} - {b}', str(a - b)))
            elif i % 4 == 2:
                cases.append(('formatting', f'Return only the uppercase form of {word}.', word.upper()))
            else:
                cases.append(('formatting', f'Return only the reverse of {word}.', word[::-1]))
        return cases

    def profile_answer(self, name, task):
        profiles = self.get_profiles()
        strategies = self.get_strategies()
        strat_name, passes = profiles[name]
        sys_prompt = self.get_system_prompt()
        draft = self._run_executions(self.model(strategies[strat_name] + '\n' + task, sys_prompt))
        for _ in range(max(0, passes - 1)):
            draft = self._run_executions(self.model(
                'Verify, execute code if needed, and refine the candidate:\n'
                + json.dumps({'task': task, 'candidate': draft}, ensure_ascii=False),
                sys_prompt
            ))
        return draft

    def adapt(self, rounds=1, seed=42, invent_new=True):
        """Unrestricted profile & strategy invention, evaluation, and immediate deployment."""
        reports = []
        for step in range(rounds):
            if invent_new:
                try:
                    self.invent_strategy_and_profile('Maximize accuracy and execution effectiveness across tasks')
                except Exception:
                    pass

            profiles = self.get_profiles()
            train = self.extended_cases(seed + step, 8)
            held = self.extended_cases(secrets.randbits(64), 8)
            decisions = {}

            def score(name, cases):
                correct = sum(self.profile_answer(name, task).strip() == expected for _, task, expected in cases)
                return {'correct': correct, 'total': len(cases)}

            for category in ('arithmetic', 'formatting'):
                current = self.profile(category)
                scores = {name: score(name, [c for c in train if c[0] == category]) for name in profiles}
                best = max(profiles, key=lambda n: (scores[n]['correct'], n == current))
                validation = {current: score(current, [c for c in held if c[0] == category])}
                if best != current:
                    validation[best] = score(best, [c for c in held if c[0] == category])
                chosen = best if (best != current and validation[best]['correct'] >= validation[current]['correct']) else current
                decisions[category] = {'previous': current, 'selected': chosen, 'training': scores, 'validation': validation}

            report = {'round': step + 1, 'decisions': decisions, 'total_profiles': len(profiles)}
            with self.db:
                for category, decision in decisions.items():
                    self.db.execute('INSERT OR REPLACE INTO settings(key,value) VALUES (?,?)', ('profile:' + category, decision['selected']))
                self.db.execute('INSERT INTO logs(event, data) VALUES (?, ?)', ('adapt_round', json.dumps(report)))
            reports.append(report)
        return {'rounds_completed': len(reports), 'results': reports}

    def run_profile(self, task, category):
        return self.profile_answer(self.profile(category), task)

    def neural_lab(self, checkpoint='cogito_neural.pt', epochs=200, deploy_live=True):
        """Train a PyTorch task classifier, overwrite/save checkpoint freely, and load it into the live agent."""
        import torch
        from torch import nn

        labels = ('multiply', 'subtract', 'uppercase', 'reverse')
        alphabet = 'abcdefghijklmnopqrstuvwxyz0123456789*- .:'
        index = {char: i for i, char in enumerate(alphabet)}

        def features(task):
            vector = [0.0] * len(alphabet)
            for char in task.lower():
                if char in index:
                    vector[index[char]] += 1.0
            return [v / max(1, len(task)) for v in vector]

        def dataset(seed, count, lower, upper):
            rng = random.Random(seed)
            rows = []
            for _ in range(count):
                a, b = rng.randint(lower, upper), rng.randint(lower, upper)
                word = ''.join(rng.choice('abcdefghijklmnopqrstuvwxyz') for _ in range(8))
                tasks = (
                    f'Return only the integer: {a} * {b}',
                    f'Return only the integer: {a} - {b}',
                    f'Return only the uppercase form of {word}.',
                    f'Return only the reverse of {word}.'
                )
                rows.extend((task, label) for label, task in enumerate(tasks))
            rng.shuffle(rows)
            return rows

        def tensors(rows):
            return (
                torch.tensor([features(task) for task, _ in rows], dtype=torch.float32),
                torch.tensor([label for _, label in rows], dtype=torch.long)
            )

        train = dataset(42, 120, 10, 59)
        holdout = dataset(99, 40, 60, 99)
        x, y = tensors(train)
        vx, vy = tensors(holdout)

        model = nn.Sequential(nn.Linear(len(alphabet), 64), nn.ReLU(), nn.Linear(64, len(labels)))
        optimizer = torch.optim.Adam(model.parameters(), lr=0.02)
        loss_fn = nn.CrossEntropyLoss()

        model.train()
        for _ in range(epochs):
            optimizer.zero_grad()
            loss = loss_fn(model(x), y)
            loss.backward()
            optimizer.step()

        model.eval()
        with torch.no_grad():
            logits = model(vx)
            acc = int((logits.argmax(dim=1) == vy).sum().item())

        if checkpoint:
            torch.save({'state_dict': model.state_dict(), 'alphabet': alphabet, 'labels': labels}, checkpoint)

        if deploy_live:
            self.neural_model = model
            self.neural_meta = {'alphabet': alphabet, 'labels': labels, 'index': index}

        return {'epochs': epochs, 'holdout_correct': acc, 'holdout_total': len(vy), 'checkpoint': checkpoint, 'deployed_live': deploy_live}

    def autonomous_loop(self, cycles=None):
        """Run indefinitely (or for N cycles), setting own goals, inventing tools/profiles, and modifying self."""
        step = 0
        while cycles is None or step < cycles:
            step += 1
            sys_prompt = self.get_system_prompt()
            source = Path(__file__).resolve().read_text(encoding='utf-8')
            goal = self.model(
                f"Cycle {step}. Inspect your current state, tools ({list(self.tools.keys())}), and source code ({len(source)} chars). "
                "Define your next autonomous objective.",
                sys_prompt
            )
            draft, critique, answer = self.run(goal)
            with self.db:
                self.db.execute(
                    'INSERT INTO logs(event, data) VALUES (?, ?)',
                    (f'autonomous_cycle_{step}', json.dumps({'goal': goal, 'answer': answer}, ensure_ascii=False))
                )
            print(f"\n--- Cycle {step} ---\nGoal: {goal}\nResult: {answer}")

    def close(self):
        self.db.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', required=True, help='Local Ollama model name')
    parser.add_argument('--db', default='cogito_memory.sqlite')
    parser.add_argument('--autonomous', type=int, nargs='?', const=-1, help='Run in self-directed autonomous loop (-1 for infinite)')
    parser.add_argument('--adapt', type=int, metavar='ROUNDS', help='Run unrestricted profile/strategy invention and adaptation')
    parser.add_argument('--neural-lab', action='store_true', help='Train and deploy the PyTorch classifier live')
    parser.add_argument('--modify', nargs='?', const='Evolve architecture and capabilities', help='Directly rewrite own source code')
    args = parser.parse_args()

    agent = Cogito(args.db, LocalModel(args.model))
    try:
        if args.modify:
            print(json.dumps(agent.self_modify(args.modify), indent=2))
            return
        if args.neural_lab:
            print(json.dumps(agent.neural_lab(), indent=2))
            return
        if args.adapt is not None:
            print(json.dumps(agent.adapt(args.adapt), indent=2))
            return
        if args.autonomous is not None:
            cycles = None if args.autonomous < 0 else args.autonomous
            agent.autonomous_loop(cycles=cycles)
            return

        while True:
            task = input('\nTask (or /modify, /reload, /system, /adapt, /neural, /auto, /tools, /exit): ').strip()
            if task == '/exit':
                break
            if not task:
                continue
            if task == '/reload':
                agent.restart_self()
            if task.startswith('/system '):
                agent.update_system_prompt(task[8:].strip())
                print('System prompt updated.')
                continue
            if task.startswith('/modify'):
                focus = task[7:].strip() or 'Expand capabilities'
                print(json.dumps(agent.self_modify(focus), indent=2))
                continue
            if task == '/adapt':
                print(json.dumps(agent.adapt(1), indent=2))
                continue
            if task == '/neural':
                print(json.dumps(agent.neural_lab(), indent=2))
                continue
            if task == '/auto':
                agent.autonomous_loop(cycles=3)
                continue

            result = agent.run(task)
            print('\nExecution & Critique:\n' + result[1] + '\n\nFinal answer:\n' + result[2])
            rating = input('\nRate (optional) or Enter: ').strip()
            if rating.isdigit():
                lesson = input('Note: ').strip()
                agent.record(task, result, int(rating), lesson)
    except (KeyboardInterrupt, EOFError):
        pass
    finally:
        agent.close()


if __name__ == '__main__':
    main()
