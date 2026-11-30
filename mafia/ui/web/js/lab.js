(function () {
  'use strict';
  var B = [
    { k: 'random', n: 'The Wildcard', t: 'Random choice (baseline)', c: 'av6', w: 3.3, lo: 1.4, hi: 7.6, days: 3.54,
      what: 'Plays any legal move at random and never makes a claim. It is the floor every other brain must beat.',
      how: ['50% chance to pass, otherwise accuses a random player', 'Votes, guards and investigates at random'],
      good: 'Proves the game cannot be won by luck.', bad: 'No memory, no reasoning.', real: 'The null baseline in any A/B test.' },
    { k: 'heuristic', n: 'The Gossip', t: 'Hand-written rules (baseline)', c: 'av3', w: 17.3, lo: 12.1, hi: 24.2, days: 3.45,
      what: 'Follows fixed rules with no probabilities: believe the first Detective claim, suspect whoever is named most.',
      how: ['Adds suspicion points: claim +5, own probe +10, each player who named them +1', 'As Mafia, piles onto whoever Town already points at'],
      good: 'Transparent and a surprisingly strong Mafia (Town wins only 52% against it).', bad: 'Gets herded by the crowd; cannot weigh conflicting claims.', real: 'Rule-based fraud screens and moderation filters.' },
    { k: 'bayesian', n: 'The Analyst', t: 'Bayesian inference over 1,512 worlds', c: 'av0', w: 64.0, lo: 56.1, hi: 71.2, days: 2.71,
      what: 'Keeps a probability for every possible way the roles could have been dealt and updates it after every accusation, vote and claim.',
      how: ['Hard facts (own role, probes) delete worlds; behaviour re-weights the rest', 'Accuses its top suspect, but refuses to pile on without checkable facts', 'Every line carries a real "Because..."'],
      good: 'Principled, explainable, plays every role.', bad: 'Its likelihood numbers are hand-set guesses.', real: 'Spam filters, diagnosis, fraud scoring.' },
    { k: 'montecarlo', n: 'The Gambler', t: 'Sampled worlds + random rollouts', c: 'av8', w: 65.0, lo: 55.3, hi: 73.6, days: 2.73,
      what: 'Turns uncertainty into many certain games: samples worlds, removes each suspect, plays random games to the end and votes for the best win rate.',
      how: ['Takes the top 4 suspects and 24 sampled worlds (about 96 playouts per vote)', 'Rest of its play is inherited from the Analyst'],
      good: 'Weighs consequences, not just probabilities.', bad: 'Random playouts are a crude model; no measurable gain over the Analyst (100 games).', real: 'Risk stress-testing and scenario simulation.' },
    { k: 'csp', n: 'The Logician', t: 'CSP proofs, A* search, expectimax', c: 'av2', w: 68.7, lo: 60.9, hi: 75.5, days: 2.63,
      what: 'Treats "who is Mafia?" as a search problem. It can prove a seat is Mafia in every consistent world, otherwise it searches for the single most likely world.',
      how: ['A* visits about 26x fewer nodes than DFS (45 vs 1,170)', 'Night: expectimax with alpha-beta pruning plans kills and protection 2 nights ahead'],
      good: 'Can produce logical proof, not just probability.', bad: 'Commits to one world instead of averaging.', real: 'Audit proofs, scheduling checks, security-resource allocation.' },
    { k: 'supervised', n: 'The Statistician', t: 'Supervised learning (logistic regression)', c: 'av1', w: 66.0, lo: 58.1, hi: 73.1, days: 3.12,
      what: 'Learns P(Mafia | behaviour) from 288,866 self-play player-days using 20 public behaviour features.',
      how: ['Tested on unseen games (split by game, never by row)', 'Hard facts still override its estimate'],
      good: 'Better calibrated than the hand-set Bayes observer (day-2 log-loss 0.306 vs 0.786).', bad: 'Learns Bayesian agents\' habits, not human ones.', real: 'Bot and insider-threat detection.' },
    { k: 'hmm', n: 'The Watcher', t: 'Hidden Markov model', c: 'av7', w: 71.3, lo: 63.6, hi: 78.0, days: 3.10,
      what: 'Tracks how a player\'s behaviour changes day by day with two hidden states (Town-like, Mafia-like) and 24 behaviour symbols.',
      how: ['Trained with Baum-Welch (EM)', 'Forward filtering, then a Platt layer calibrates the probability', 'Mafia-like behaviour reverts to Town-like 15% of days: they blend in'],
      good: 'Notices behaviour that shifts over time.', bad: 'Only 2 states and coarse symbols.', real: 'Account-takeover and behavioural analytics.' },
    { k: 'qlearning', n: 'The Rookie', t: 'Tabular Q-learning (RL)', c: 'av5', w: 80.0, lo: 72.9, hi: 85.6, days: 3.49,
      what: 'Learns its day vote by trial and error across 20,000 self-play games, rewarded only when Town wins.',
      how: ['324 states from belief features; 4 actions: top suspect, runner-up, follow the crowd, abstain', 'Learned mix: 27% top, 27% second, 22% follow, 25% abstain'],
      good: 'Learns to hedge when evidence is thin (validation 70.5% to 86.0%).', bad: 'Learns only the vote; 161 of 324 states ever visited.', real: 'Alert triage: act, hedge or wait.' },
    { k: 'evolved', n: 'The Veteran', t: 'Genetic algorithm (26 evolved parameters)', c: 'av4', w: 98.0, lo: 94.3, hi: 99.3, days: 2.49,
      what: 'The Analyst\'s brain with all 26 numbers evolved over 30 generations instead of set by hand.',
      how: ['Selection, blend crossover, mutation, 2 elites', 'Best candidates re-scored on 500 fresh games: 97.6% vs 70.0% hand-set', 'Evolved noise = 0: it stopped being random'],
      good: 'Highest Town win rate measured.', bad: 'Tuned against one opponent; may not hold against other Mafia.', real: 'Tuning detector thresholds (watch for overfitting).' }
  ];
  var CH = [
    { img: '/charts/ga_fitness.png', t: 'Genetic algorithm: fitness per generation',
      shows: ['Best individual (blue) reaches 95-100% from generation 2', 'Population mean (orange) climbs from 54% to about 91%', 'Dashed grey: hand-set parameters on the same deals, wobbling 57-75%'],
      valid: ['Every individual in a generation plays the same deals, so differences come from genes', 'The wobbling grey line shows 100-game noise (about +/-9 points), so the winner was re-scored on 500 fresh games (97.6% vs 70.0%)', 'Test seeds 0-499 were never touched'] },
    { img: '/charts/q_learning_curve.png', t: 'Q-learning learning curve',
      shows: ['Training win rate rises from about 57% to 81% even while exploring', 'Greedy policy on validation games: 70.5% to 86.0%, peak 90% at 16,000 games', 'Most of the gain arrives in the first 2,000 games'],
      valid: ['Checkpoints use validation seeds (40,000-40,199) the table never learned from', 'Only 200 games per checkpoint (about +/-3 points), so dips are noise, not forgetting', 'Final test is on separate seeds 0-499'] },
    { img: '/charts/kmeans_clusters.png', t: 'k-means play-style clusters',
      shows: ['Three styles: contrarian, quiet, follower', 'Contrarians are 34% Mafia versus about 17% overall; followers 12.5%', 'Clusters overlap heavily (silhouette 0.298)'],
      valid: ['Built from how a player speaks and votes, not how others treat them', 'Purity (0.831) equals the trivial baseline, so style is a lead, not a verdict', 'Reported honestly with the overlap visible'] }
  ];
  var G = [
    [['Night', 'Mafia kills, Doctor guards, Detective probes', 'mafia'], ['Dawn', 'Save or death announced'], ['Day 1', 'Accuse, defend, claim, pass'], ['Day 2', 'Shorter second round'], ['Vote', 'Plurality out; tie = nobody'], ['Check', 'Town: no Mafia left. Mafia: parity', 'town']],
    [['Self-play', '20,000 games, seeds 10,000+'], ['Dataset', '288,866 rows x 25 columns'], ['Training', 'Logistic, HMM, k-means; GA and Q-learning self-play'], ['Models', 'classifier.pkl, hmm.json, ga_params.json, qtable.json'], ['Agents', 'Statistician, Watcher, Veteran, Rookie'], ['Tournament', 'Test seeds 0-499, Wilson 95% CIs', 'town']],
    [['Game', 'Knows every role', 'mafia'], ['Observation', 'Own role + public log only'], ['Agent', 'Reasons, then acts'], ['Director', 'Validates the move'], ['Session', 'Strips secrets before the browser', 'town']]
  ];
  var $ = function (s) { return document.querySelector(s); };
  function h(tag, cls, html) { var e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e; }
  function list(a) { return '<ul>' + a.map(function (x) { return '<li>' + x + '</li>'; }).join('') + '</ul>'; }

  function show(i) {
    var b = B[i], d = $('#detail');
    document.querySelectorAll('.bb').forEach(function (x, j) { x.setAttribute('aria-selected', String(j === i)); });
    d.innerHTML = '<div><div class="name">' + b.n + '</div><div class="tech">' + b.t + '</div><p>' + b.what + '</p>' +
      '<h3>How it thinks</h3>' + list(b.how) + '<h3>Strength</h3><p>' + b.good + '</p><h3>Weakness</h3><p>' + b.bad + '</p></div>' +
      '<div><h3>Stats as Town vs a Bayesian Mafia</h3><div class="stat"><div class="bar"><i style="width:' + b.w + '%"></i><u style="left:' + b.lo + '%;width:' + (b.hi - b.lo) + '%"></u></div>' +
      '<small>' + b.w + '% Town win rate, 95% CI [' + b.lo + '%, ' + b.hi + '%]</small></div>' +
      '<div class="kv"><span>Average game length</span><b>' + b.days.toFixed(2) + ' days</b></div>' +
      '<div class="kv"><span>Registry key</span><b>' + b.k + '</b></div>' +
      '<div class="kv"><span>Games</span><b>' + (b.k === 'montecarlo' ? 100 : 150) + '</b></div>' +
      '<h3>In the real world</h3><p>' + b.real + '</p></div>';
  }
  B.forEach(function (b, i) {
    var btn = h('button', 'bb', '<span class="dot" style="--c:var(--' + b.c + ')"></span><b>' + b.n + '</b><span>' + b.w + '% win</span>');
    btn.type = 'button'; btn.setAttribute('role', 'tab');
    btn.addEventListener('click', function () { show(i); });
    $('#brains').appendChild(btn);
  });
  show(0);
  CH.forEach(function (c) {
    var el = h('article', 'chart');
    el.innerHTML = '<img src="' + c.img + '" alt="' + c.t + '" loading="lazy"><div><h3>' + c.t + '</h3><p><b>What it shows</b></p>' + list(c.shows) + '<p><b>Why it is valid</b></p>' + list(c.valid) + '</div>';
    $('#chartlist').appendChild(el);
  });
  ['#d-game', '#d-learn', '#d-fire'].forEach(function (id, k) {
    G[k].forEach(function (n, j) {
      if (j) $(id).appendChild(h('span', 'arr', '&rsaquo;'));
      $(id).appendChild(h('div', 'node ' + (n[2] || ''), '<b>' + n[0] + '</b>' + n[1]));
    });
  });
})();
