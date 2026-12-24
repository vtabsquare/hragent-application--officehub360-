// // import { state } from '../state.js';
// // import { listEmployees } from '../features/employeeApi.js';
// // import { startNotificationPolling } from '../features/notificationApi.js';

// // export const renderLoginPage = () => {
// //     const content = `
// //         <button id="theme-toggle" class="theme-toggle" aria-label="Toggle Theme">
// //             <svg class="toggle-icon sun-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
// //                 <circle cx="12" cy="12" r="5"></circle>
// //                 <path d="M12 1v2M12 21v2M4.22 4.22l1.42 1.42M18.36 18.36l1.42 1.42M1 12h2M21 12h2M4.22 19.78l1.42-1.42M18.36 5.64l1.42-1.42"></path>
// //             </svg>
// //             <svg class="toggle-icon moon-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
// //                 <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"></path>
// //             </svg>
// //         </button>

// //         <div class="app-container split-layout">
// //             <div class="robot-section">
// //                 <div class="celestial-wrapper">
// //                     <svg class="celestial-body sun" viewBox="0 0 100 100">
// //                         <circle cx="50" cy="50" r="30" fill="#FDB813" />
// //                         <g stroke="#FDB813" stroke-width="4" stroke-linecap="round">
// //                             <line x1="50" y1="10" x2="50" y2="5" />
// //                             <line x1="50" y1="90" x2="50" y2="95" />
// //                             <line x1="10" y1="50" x2="5" y2="50" />
// //                             <line x1="90" y1="50" x2="95" y2="50" />
// //                             <line x1="22" y1="22" x2="18" y2="18" />
// //                             <line x1="78" y1="78" x2="82" y2="82" />
// //                             <line x1="22" y1="78" x2="18" y2="82" />
// //                             <line x1="78" y1="22" x2="82" y2="18" />
// //                         </g>
// //                     </svg>
// //                     <svg class="celestial-body moon" viewBox="0 0 100 100">
// //                         <path d="M50 15 A 35 35 0 1 0 85 50 A 28 28 0 1 1 50 15" fill="#F4F6F0" />
// //                         <circle cx="30" cy="40" r="3" fill="#E0E0E0" opacity="0.5" />
// //                         <circle cx="60" cy="70" r="5" fill="#E0E0E0" opacity="0.5" />
// //                         <circle cx="45" cy="60" r="2" fill="#E0E0E0" opacity="0.5" />
// //                     </svg>
// //                 </div>

// //                 <svg id="robot" viewBox="0 0 400 600" xmlns="http://www.w3.org/2000/svg">
// //                     <defs>
// //                         <linearGradient id="metal-gradient" x1="0%" y1="0%" x2="100%" y2="100%">
// //                             <stop offset="0%" stop-color="#e2e8f0" />
// //                             <stop offset="50%" stop-color="#94a3b8" />
// //                             <stop offset="100%" stop-color="#475569" />
// //                         </linearGradient>
// //                         <linearGradient id="metal-dark" x1="0%" y1="0%" x2="0%" y2="100%">
// //                             <stop offset="0%" stop-color="#475569" />
// //                             <stop offset="100%" stop-color="#1e293b" />
// //                         </linearGradient>
// //                         <filter id="glow" x="-50%" y="-50%" width="200%" height="200%">
// //                             <feGaussianBlur stdDeviation="4" result="coloredBlur" />
// //                             <feMerge>
// //                                 <feMergeNode in="coloredBlur" />
// //                                 <feMergeNode in="SourceGraphic" />
// //                             </feMerge>
// //                         </filter>
// //                         <linearGradient id="screen-shine" x1="0%" y1="0%" x2="100%" y2="100%">
// //                             <stop offset="0%" stop-color="rgba(255,255,255,0.1)" />
// //                             <stop offset="45%" stop-color="rgba(255,255,255,0)" />
// //                             <stop offset="55%" stop-color="rgba(255,255,255,0)" />
// //                             <stop offset="100%" stop-color="rgba(255,255,255,0.05)" />
// //                         </linearGradient>
// //                     </defs>
// //                     <g id="robot-group">
// //                         <rect x="180" y="230" width="40" height="40" fill="url(#metal-dark)" rx="5" />
// //                         <path d="M 180 240 L 220 240" stroke="#334155" stroke-width="2" />
// //                         <path d="M 180 250 L 220 250" stroke="#334155" stroke-width="2" />
// //                         <path d="M 180 260 L 220 260" stroke="#334155" stroke-width="2" />
// //                         <path d="M 100 270 Q 200 250 300 270 L 280 500 Q 200 520 120 500 Z" fill="url(#metal-gradient)" stroke="#334155" stroke-width="2" />
// //                         <path d="M 140 300 L 260 300 L 250 420 L 150 420 Z" fill="#1e293b" stroke="#475569" stroke-width="2" />
// //                         <circle cx="200" cy="360" r="25" fill="#1e1b4b" stroke="#312e81" stroke-width="2" />
// //                         <circle cx="200" cy="360" r="15" fill="#6366f1" filter="url(#glow)" class="power-core" />
// //                         <circle cx="90" cy="290" r="25" fill="url(#metal-dark)" />
// //                         <circle cx="310" cy="290" r="25" fill="url(#metal-dark)" />
// //                         <path d="M 90 290 Q 50 350 60 420" stroke="url(#metal-gradient)" stroke-width="24" stroke-linecap="round" fill="none" />
// //                         <path d="M 310 290 Q 350 350 340 420" stroke="url(#metal-gradient)" stroke-width="24" stroke-linecap="round" fill="none" />
// //                         <circle cx="60" cy="420" r="18" fill="#334155" />
// //                         <circle cx="340" cy="420" r="18" fill="#334155" />
// //                         <g id="robot-head-group" transform="translate(0, 0)">
// //                             <line x1="200" y1="100" x2="200" y2="50" stroke="#94a3b8" stroke-width="4" />
// //                             <circle cx="200" cy="45" r="6" fill="#ef4444" class="antenna-light" filter="url(#glow)" />
// //                             <rect x="110" y="100" width="180" height="150" rx="40" fill="url(#metal-gradient)" stroke="#94a3b8" stroke-width="2" />
// //                             <rect x="90" y="150" width="20" height="50" rx="5" fill="#475569" />
// //                             <rect x="290" y="150" width="20" height="50" rx="5" fill="#475569" />
// //                             <rect x="125" y="120" width="150" height="100" rx="25" fill="#0f172a" stroke="#1e293b" stroke-width="4" />
// //                             <g id="eyes">
// //                                 <g class="eye" transform="translate(160, 160)">
// //                                     <rect x="-18" y="-18" width="36" height="36" rx="10" fill="#00ff9d" class="eye-shape" filter="url(#glow)" />
// //                                     <rect x="-5" y="-5" width="10" height="10" rx="2" fill="#003d24" class="pupil" opacity="0.7" />
// //                                 </g>
// //                                 <g class="eye" transform="translate(240, 160)">
// //                                     <rect x="-18" y="-18" width="36" height="36" rx="10" fill="#00ff9d" class="eye-shape" filter="url(#glow)" />
// //                                     <rect x="-5" y="-5" width="10" height="10" rx="2" fill="#003d24" class="pupil" opacity="0.7" />
// //                                 </g>
// //                             </g>
// //                             <rect x="125" y="120" width="150" height="100" rx="25" fill="url(#screen-shine)" pointer-events="none" />
// //                             <path id="mouth" d="M 170 200 Q 200 210 230 200" stroke="#00ff9d" stroke-width="3" stroke-linecap="round" fill="none" filter="url(#glow)" opacity="0.8" />
// //                         </g>
// //                     </g>
// //                 </svg>
// //             </div>

// //             <div class="login-section">
// //                 <div class="login-wrapper">
// //                     <div class="login-card">
// //                         <div class="brand">
// //                             <h1>VTab Square</h1>
// //                             <p>Welcome back, Commander.</p>
// //                         </div>
// //                         <form id="login-form">
// //                             <div class="input-group email-group">
// //                                 <label for="login-email">Email</label>
// //                                 <div class="input-wrapper" id="email-wrapper">
// //                                     <svg id="mini-robot" viewBox="0 0 100 100" class="mini-robot">
// //                                         <defs>
// //                                             <linearGradient id="mini-metal" x1="0%" y1="0%" x2="100%" y2="100%">
// //                                                 <stop offset="0%" style="stop-color:var(--text-secondary);stop-opacity:1" />
// //                                                 <stop offset="100%" style="stop-color:var(--text-muted);stop-opacity:1" />
// //                                             </linearGradient>
// //                                         </defs>
// //                                         <rect x="15" y="30" width="70" height="55" rx="15" fill="url(#mini-metal)" stroke="#475569" stroke-width="2" />
// //                                         <rect x="20" y="45" width="60" height="20" rx="8" fill="#0f172a" />
// //                                         <circle class="mini-eye left" cx="35" cy="55" r="6" fill="#00ff9d" />
// //                                         <circle class="mini-eye right" cx="65" cy="55" r="6" fill="#00ff9d" />
// //                                         <path d="M25 48 Q 30 48 35 50" stroke="rgba(255,255,255,0.3)" stroke-width="2" fill="none" />
// //                                         <line x1="30" y1="30" x2="25" y2="10" stroke="#64748b" stroke-width="2" />
// //                                         <line x1="70" y1="30" x2="75" y2="10" stroke="#64748b" stroke-width="2" />
// //                                         <circle cx="25" cy="10" r="3" fill="#ef4444" />
// //                                         <circle cx="75" cy="10" r="3" fill="#ef4444" />
// //                                     </svg>
// //                                     <svg class="mini-hands" viewBox="0 0 100 100">
// //                                         <circle cx="15" cy="15" r="8" fill="#cbd5e1" stroke="#475569" stroke-width="2" />
// //                                         <circle cx="85" cy="15" r="8" fill="#cbd5e1" stroke="#475569" stroke-width="2" />
// //                                     </svg>
// //                                     <input type="email" id="login-email" name="email" placeholder="name@vtab.com" required autocomplete="off">
// //                                 </div>
// //                             </div>
// //                             <div class="input-group">
// //                                 <label for="login-password">Password</label>
// //                                 <div class="password-wrapper">
// //                                     <input type="password" id="login-password" name="password" placeholder="••••••••" required>
// //                                     <button type="button" class="icon-btn" id="toggle-password">
// //                                         <svg class="eye-icon" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
// //                                             <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"></path>
// //                                             <circle cx="12" cy="12" r="3"></circle>
// //                                         </svg>
// //                                         <svg class="eye-off-icon hidden" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
// //                                             <path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19m-6.72-1.07a3 3 0 1 1-4.24-4.24"></path>
// //                                             <line x1="1" y1="1" x2="23" y2="23"></line>
// //                                         </svg>
// //                                     </button>
// //                                 </div>
// //                             </div>
// //                             <button type="submit" class="login-btn" id="login-btn">
// //                                 <span class="btn-text">Login</span>
// //                                 <div class="loader hidden"></div>
// //                             </button>
// //                             <p id="login-error" class="login-error" style="display:none;"></p>
// //                         </form>
// //                         <div class="footer">
// //                             <p>Secure Access Terminal v2.0</p>
// //                         </div>
// //                     </div>
// //                 </div>
// //             </div>
// //         </div>
// //     `;
// //     document.getElementById('app-content').innerHTML = content;

// //     const form = document.getElementById('login-form');
// //     const err = document.getElementById('login-error');
// //     const loginBtn = document.getElementById('login-btn');
// //     const btnText = loginBtn.querySelector('.btn-text');
// //     const loader = loginBtn.querySelector('.loader');
// //     const emailInput = document.getElementById('login-email');
// //     const passwordInput = document.getElementById('login-password');
// //     const robot = document.getElementById('robot');
// //     const robotHead = document.getElementById('robot-head-group');
// //     const eyes = document.querySelectorAll('.eye');
// //     const pupils = document.querySelectorAll('.pupil');

// //     // Robot Eye Tracking
// //     document.addEventListener('mousemove', (e) => {
// //         if (!robotHead) return;
// //         const rekt = robot.getBoundingClientRect();
// //         const robotHeadX = rekt.left + rekt.width * 0.5;
// //         const robotHeadY = rekt.top + rekt.height * 0.3;
// //         const mouseX = e.clientX;
// //         const mouseY = e.clientY;
// //         const angleDeg = angle(mouseX, mouseY, robotHeadX, robotHeadY);
// //         const maxDist = 14;
// //         const dist = Math.min(distance(mouseX, mouseY, robotHeadX, robotHeadY) / 25, maxDist);
// //         const x = Math.cos(angleDeg * Math.PI / 180) * dist;
// //         const y = Math.sin(angleDeg * Math.PI / 180) * dist;
// //         pupils.forEach(pupil => pupil.setAttribute('transform', `translate(${x}, ${y})`));
// //         const headX = Math.max(Math.min((mouseX - window.innerWidth / 2) / 60, 15), -15);
// //         const headY = Math.max(Math.min((mouseY - window.innerHeight / 2) / 60, 10), -10);
// //         robotHead.setAttribute('transform', `translate(${headX}, ${headY})`);
// //     });

// //     function angle(cx, cy, ex, ey) {
// //         const dy = cy - ey;
// //         const dx = cx - ex;
// //         return Math.atan2(dy, dx) * 180 / Math.PI;
// //     }

// //     function distance(x1, y1, x2, y2) {
// //         return Math.sqrt(Math.pow(x1 - x2, 2) + Math.pow(y1 - y2, 2));
// //     }

// //     // Blinking
// //     function blink() {
// //         if (robot.classList.contains('robot-error') || robot.classList.contains('robot-success')) return;
// //         eyes.forEach(eye => eye.classList.add('blink'));
// //         setTimeout(() => eyes.forEach(eye => eye.classList.remove('blink')), 150);
// //         setTimeout(blink, Math.random() * 4000 + 2000);
// //     }
// //     setTimeout(blink, 3000);

// //     // Mouse Spotlight & 3D Tilt
// //     const loginCard = document.querySelector('.login-card');
// //     document.addEventListener('mousemove', (e) => {
// //         const x = e.clientX;
// //         const y = e.clientY;
// //         document.body.style.setProperty('--mouse-x', `${x}px`);
// //         document.body.style.setProperty('--mouse-y', `${y}px`);
// //         if (loginCard) {
// //             const rect = loginCard.getBoundingClientRect();
// //             const cardX = rect.left + rect.width / 2;
// //             const cardY = rect.top + rect.height / 2;
// //             const angleX = (y - cardY) / 25;
// //             const angleY = (cardX - x) / 25;
// //             loginCard.style.transform = `rotateX(${angleX}deg) rotateY(${angleY}deg)`;
// //             loginCard.style.setProperty('--border-x', `${x - rect.left}px`);
// //             loginCard.style.setProperty('--border-y', `${y - rect.top}px`);
// //         }
// //     });
// //     document.addEventListener('mouseleave', () => {
// //         if (loginCard) loginCard.style.transform = 'rotateX(0) rotateY(0)';
// //     });

// //     // Magnetic Button
// //     loginBtn.addEventListener('mousemove', (e) => {
// //         const rect = loginBtn.getBoundingClientRect();
// //         const x = e.clientX - rect.left - rect.width / 2;
// //         const y = e.clientY - rect.top - rect.height / 2;
// //         const intensity = 0.08; // softer magnetic effect
// //         loginBtn.style.transform = `translate(${x * intensity}px, ${y * intensity}px)`;
// //     });
// //     loginBtn.addEventListener('mouseleave', () => {
// //         loginBtn.style.transform = 'translate(0, 0)';
// //     });

// //     // Mini Robot
// //     const miniRobot = document.getElementById('mini-robot');
// //     const emailRegex = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
// //     emailInput.addEventListener('input', (e) => {
// //         if (emailRegex.test(e.target.value)) {
// //             if (!miniRobot.classList.contains('bounce')) {
// //                 miniRobot.classList.add('bounce');
// //                 setTimeout(() => miniRobot.classList.remove('bounce'), 1000);
// //             }
// //         }
// //     });

// //     // Theme Toggle
// //     const themeToggle = document.getElementById('theme-toggle');
// //     const body = document.body;
// //     if (localStorage.getItem('theme') === 'light') {
// //         body.classList.add('light-mode');
// //     }
// //     themeToggle.addEventListener('click', () => {
// //         body.classList.toggle('light-mode');
// //         robot.classList.add('celebrate');
// //         setTimeout(() => robot.classList.remove('celebrate'), 800);
// //         localStorage.setItem('theme', body.classList.contains('light-mode') ? 'light' : 'dark');
// //     });

// //     // Mini Robot Peek
// //     const miniEyes = document.querySelectorAll('.mini-eye');
// //     const emailWrapper = document.getElementById('email-wrapper');
// //     emailInput.addEventListener('focus', () => emailWrapper.classList.add('peek'));
// //     emailInput.addEventListener('blur', () => emailWrapper.classList.remove('peek'));

// //     // Robot Typing Effect
// //     [emailInput, passwordInput].forEach(input => {
// //         input.addEventListener('input', (e) => {
// //             robot.classList.add('robot-typing');
// //             clearTimeout(input.typingTimeout);
// //             input.typingTimeout = setTimeout(() => robot.classList.remove('robot-typing'), 500);
// //             if (input === emailInput) {
// //                 const length = e.target.value.length;
// //                 const progress = Math.min(length, 30) / 30;
// //                 const currentOffset = -6 + (progress * 12);
// //                 miniEyes.forEach(eye => {
// //                     const baseCx = eye.classList.contains('left') ? 35 : 65;
// //                     eye.setAttribute('cx', baseCx + currentOffset);
// //                 });
// //             }
// //         });
// //     });

// //     passwordInput.addEventListener('focus', () => robot.classList.add('robot-smile'));
// //     passwordInput.addEventListener('blur', () => robot.classList.remove('robot-smile'));

// //     // Password Toggle
// //     const toggleBtn = document.getElementById('toggle-password');
// //     const eyeIcon = document.querySelector('.eye-icon');
// //     const eyeOffIcon = document.querySelector('.eye-off-icon');
// //     toggleBtn.addEventListener('click', () => {
// //         const type = passwordInput.getAttribute('type') === 'password' ? 'text' : 'password';
// //         passwordInput.setAttribute('type', type);
// //         if (type === 'text') {
// //             eyeIcon.classList.add('hidden');
// //             eyeOffIcon.classList.remove('hidden');
// //         } else {
// //             eyeIcon.classList.remove('hidden');
// //             eyeOffIcon.classList.add('hidden');
// //         }
// //     });

// //     // Login Logic (PRESERVED)
// //     form.addEventListener('submit', async (e) => {
// //         e.preventDefault();
// //         err.style.display = 'none';
// //         const email = emailInput.value.trim();
// //         const password = passwordInput.value;

// //         if (!email || !password) {
// //             err.textContent = 'Email and password are required';
// //             err.style.display = 'block';
// //             handleError();
// //             return;
// //         }

// //         loginBtn.disabled = true;
// //         btnText.classList.add('hidden');
// //         loader.classList.remove('hidden');

// //         try {
// //             const res = await fetch('http://localhost:5000/api/login', {
// //                 method: 'POST',
// //                 headers: { 'Content-Type': 'application/json' },
// //                 body: JSON.stringify({ username: email, password })
// //             });
// //             const data = await res.json();

// //             if (!res.ok) {
// //                 loginBtn.disabled = false;
// //                 btnText.classList.remove('hidden');
// //                 loader.classList.add('hidden');
// //                 err.textContent = data.message || 'Login failed';
// //                 err.style.display = 'block';
// //                 handleError();
// //                 return;
// //             }

// //             handleSuccess();

// //             const u = data.user || {};
// //             const displayName = u.name || u.full_name || u.username || email;
// //             const empId = u.employee_id || u.id || u.emp_id || u.email || email;
// //             state.user = {
// //                 name: displayName,
// //                 initials: String(displayName).split(' ').map(x => x[0]).join('').slice(0, 2).toUpperCase() || 'US',
// //                 id: empId,
// //                 email,
// //                 designation: u.designation || '',
// //                 is_admin: !!u.is_admin
// //             };
// //             state.authenticated = true;
// //             try {
// //                 localStorage.setItem('auth', JSON.stringify({ authenticated: true, user: state.user }));
// //             } catch { }

// //             try {
// //                 const all = await listEmployees(1, 5000);
// //                 const match = (all.items || []).find(e => (e.email || '').toLowerCase() === email.toLowerCase());
// //                 if (match && match.employee_id) {
// //                     state.user.id = match.employee_id;
// //                     try { localStorage.setItem('auth', JSON.stringify({ authenticated: true, user: state.user })); } catch { }
// //                 }
// //             } catch { }

// //             startNotificationPolling();

// //             setTimeout(() => {
// //                 const appContent = document.getElementById('app-content');
// //                 if (appContent) appContent.classList.add('page-exit-anim');
// //                 setTimeout(() => {
// //                     window.location.href = '/index.html#/';
// //                 }, 900);
// //             }, 1000);

// //         } catch (ex) {
// //             loginBtn.disabled = false;
// //             btnText.classList.remove('hidden');
// //             loader.classList.add('hidden');
// //             err.textContent = ex.message || 'Unexpected error';
// //             err.style.display = 'block';
// //             handleError();
// //         }
// //     });

// //     function handleError() {
// //         robot.classList.remove('robot-success');
// //         robot.classList.add('robot-error');
// //         robot.classList.add('shake');
// //         setTimeout(() => robot.classList.remove('shake'), 500);
// //         setTimeout(() => robot.classList.remove('robot-error'), 2000);
// //     }

// //     function handleSuccess() {
// //         robot.classList.remove('robot-error');
// //         robot.classList.add('robot-success');
// //         btnText.textContent = 'Access Granted';
// //         btnText.classList.remove('hidden');
// //         loader.classList.add('hidden');
// //     }
// // };

// import { state } from '../state.js';
// import { listEmployees } from '../features/employeeApi.js';
// import { startNotificationPolling } from '../features/notificationApi.js';
import { API_BASE_URL } from '../config.js';
import { deriveRoleInfo } from '../utils/accessHelpers.js';

// export const renderLoginPage = () => {
//     const content = `
//         <button id="theme-toggle" class="theme-toggle" aria-label="Toggle Theme">
//             <svg class="toggle-icon sun-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
//                 <circle cx="12" cy="12" r="5"></circle>
//                 <path d="M12 1v2M12 21v2M4.22 4.22l1.42 1.42M18.36 18.36l1.42 1.42M1 12h2M21 12h2M4.22 19.78l1.42-1.42M18.36 5.64l1.42-1.42"></path>
//             </svg>
//             <svg class="toggle-icon moon-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
//                 <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"></path>
//             </svg>
//         </button>

//         <div class="app-container split-layout">
//             <div class="robot-section">
//                 <div class="celestial-wrapper">
//                     <svg class="celestial-body sun" viewBox="0 0 100 100">
//                         <circle cx="50" cy="50" r="30" fill="#FDB813" />
//                         <g stroke="#FDB813" stroke-width="4" stroke-linecap="round">
//                             <line x1="50" y1="10" x2="50" y2="5" />
//                             <line x1="50" y1="90" x2="50" y2="95" />
//                             <line x1="10" y1="50" x2="5" y2="50" />
//                             <line x1="90" y1="50" x2="95" y2="50" />
//                             <line x1="22" y1="22" x2="18" y2="18" />
//                             <line x1="78" y1="78" x2="82" y2="82" />
//                             <line x1="22" y1="78" x2="18" y2="82" />
//                             <line x1="78" y1="22" x2="82" y2="18" />
//                         </g>
//                     </svg>
//                     <svg class="celestial-body moon" viewBox="0 0 100 100">
//                         <path d="M50 15 A 35 35 0 1 0 85 50 A 28 28 0 1 1 50 15" fill="#F4F6F0" />
//                         <circle cx="30" cy="40" r="3" fill="#E0E0E0" opacity="0.5" />
//                         <circle cx="60" cy="70" r="5" fill="#E0E0E0" opacity="0.5" />
//                         <circle cx="45" cy="60" r="2" fill="#E0E0E0" opacity="0.5" />
//                     </svg>
//                 </div>

//                 <svg id="robot" viewBox="0 0 400 600" xmlns="http://www.w3.org/2000/svg">
//                     <defs>
//                         <linearGradient id="metal-gradient" x1="0%" y1="0%" x2="100%" y2="100%">
//                             <stop offset="0%" stop-color="#e2e8f0" />
//                             <stop offset="50%" stop-color="#94a3b8" />
//                             <stop offset="100%" stop-color="#475569" />
//                         </linearGradient>
//                         <linearGradient id="metal-dark" x1="0%" y1="0%" x2="0%" y2="100%">
//                             <stop offset="0%" stop-color="#475569" />
//                             <stop offset="100%" stop-color="#1e293b" />
//                         </linearGradient>
//                         <filter id="glow" x="-50%" y="-50%" width="200%" height="200%">
//                             <feGaussianBlur stdDeviation="4" result="coloredBlur" />
//                             <feMerge>
//                                 <feMergeNode in="coloredBlur" />
//                                 <feMergeNode in="SourceGraphic" />
//                             </feMerge>
//                         </filter>
//                         <linearGradient id="screen-shine" x1="0%" y1="0%" x2="100%" y2="100%">
//                             <stop offset="0%" stop-color="rgba(255,255,255,0.1)" />
//                             <stop offset="45%" stop-color="rgba(255,255,255,0)" />
//                             <stop offset="55%" stop-color="rgba(255,255,255,0)" />
//                             <stop offset="100%" stop-color="rgba(255,255,255,0.05)" />
//                         </linearGradient>
//                     </defs>
//                     <g id="robot-group">
//                         <rect x="180" y="230" width="40" height="40" fill="url(#metal-dark)" rx="5" />
//                         <path d="M 180 240 L 220 240" stroke="#334155" stroke-width="2" />
//                         <path d="M 180 250 L 220 250" stroke="#334155" stroke-width="2" />
//                         <path d="M 180 260 L 220 260" stroke="#334155" stroke-width="2" />
//                         <path d="M 100 270 Q 200 250 300 270 L 280 500 Q 200 520 120 500 Z" fill="url(#metal-gradient)" stroke="#334155" stroke-width="2" />
//                         <path d="M 140 300 L 260 300 L 250 420 L 150 420 Z" fill="#1e293b" stroke="#475569" stroke-width="2" />
//                         <circle cx="200" cy="360" r="25" fill="#1e1b4b" stroke="#312e81" stroke-width="2" />
//                         <circle cx="200" cy="360" r="15" fill="#6366f1" filter="url(#glow)" class="power-core" />
//                         <circle cx="90" cy="290" r="25" fill="url(#metal-dark)" />
//                         <circle cx="310" cy="290" r="25" fill="url(#metal-dark)" />
//                         <path d="M 90 290 Q 50 350 60 420" stroke="url(#metal-gradient)" stroke-width="24" stroke-linecap="round" fill="none" />
//                         <path d="M 310 290 Q 350 350 340 420" stroke="url(#metal-gradient)" stroke-width="24" stroke-linecap="round" fill="none" />
//                         <circle cx="60" cy="420" r="18" fill="#334155" />
//                         <circle cx="340" cy="420" r="18" fill="#334155" />
//                         <g id="robot-head-group" transform="translate(0, 0)">
//                             <line x1="200" y1="100" x2="200" y2="50" stroke="#94a3b8" stroke-width="4" />
//                             <circle cx="200" cy="45" r="6" fill="#ef4444" class="antenna-light" filter="url(#glow)" />
//                             <rect x="110" y="100" width="180" height="150" rx="40" fill="url(#metal-gradient)" stroke="#94a3b8" stroke-width="2" />
//                             <rect x="90" y="150" width="20" height="50" rx="5" fill="#475569" />
//                             <rect x="290" y="150" width="20" height="50" rx="5" fill="#475569" />
//                             <rect x="125" y="120" width="150" height="100" rx="25" fill="#0f172a" stroke="#1e293b" stroke-width="4" />
//                             <g id="eyes">
//                                 <g class="eye" transform="translate(160, 160)">
//                                     <rect x="-18" y="-18" width="36" height="36" rx="10" fill="#00ff9d" class="eye-shape" filter="url(#glow)" />
//                                     <rect x="-5" y="-5" width="10" height="10" rx="2" fill="#003d24" class="pupil" opacity="0.7" />
//                                 </g>
//                                 <g class="eye" transform="translate(240, 160)">
//                                     <rect x="-18" y="-18" width="36" height="36" rx="10" fill="#00ff9d" class="eye-shape" filter="url(#glow)" />
//                                     <rect x="-5" y="-5" width="10" height="10" rx="2" fill="#003d24" class="pupil" opacity="0.7" />
//                                 </g>
//                             </g>
//                             <rect x="125" y="120" width="150" height="100" rx="25" fill="url(#screen-shine)" pointer-events="none" />
//                             <path id="mouth" d="M 170 200 Q 200 210 230 200" stroke="#00ff9d" stroke-width="3" stroke-linecap="round" fill="none" filter="url(#glow)" opacity="0.8" />
//                         </g>
//                     </g>
//                 </svg>
//             </div>

//             <div class="login-section">
//                 <div class="login-wrapper">
//                     <div class="login-card">
//                         <div class="brand">
//                             <h1>VTab Square</h1>
//                             <p>Welcome back, Commander.</p>
//                         </div>
//                         <form id="login-form">
//                             <div class="input-group email-group">
//                                 <label for="login-email">Email</label>
//                                 <div class="input-wrapper" id="email-wrapper">
//                                     <svg id="mini-robot" viewBox="0 0 100 100" class="mini-robot">
//                                         <defs>
//                                             <linearGradient id="mini-metal" x1="0%" y1="0%" x2="100%" y2="100%">
//                                                 <stop offset="0%" style="stop-color:#cbd5e1;stop-opacity:1" />
//                                                 <stop offset="100%" style="stop-color:#94a3b8;stop-opacity:1" />
//                                             </linearGradient>
//                                         </defs>
//                                         <rect x="15" y="30" width="70" height="55" rx="15" fill="url(#mini-metal)" stroke="#475569" stroke-width="2" />
//                                         <rect x="20" y="45" width="60" height="20" rx="8" fill="#0f172a" />
//                                         <circle class="mini-eye left" cx="35" cy="55" r="6" fill="#00ff9d" />
//                                         <circle class="mini-eye right" cx="65" cy="55" r="6" fill="#00ff9d" />
//                                         <path d="M25 48 Q 30 48 35 50" stroke="rgba(255,255,255,0.3)" stroke-width="2" fill="none" />
//                                         <line x1="30" y1="30" x2="25" y2="10" stroke="#64748b" stroke-width="2" />
//                                         <line x1="70" y1="30" x2="75" y2="10" stroke="#64748b" stroke-width="2" />
//                                         <circle cx="25" cy="10" r="3" fill="#ef4444" />
//                                         <circle cx="75" cy="10" r="3" fill="#ef4444" />
//                                     </svg>
//                                     <svg class="mini-hands" viewBox="0 0 100 100">
//                                         <circle cx="15" cy="15" r="8" fill="#cbd5e1" stroke="#475569" stroke-width="2" />
//                                         <circle cx="85" cy="15" r="8" fill="#cbd5e1" stroke="#475569" stroke-width="2" />
//                                     </svg>
//                                     <input type="email" id="login-email" name="email" placeholder="name@vtab.com" required autocomplete="off">
//                                 </div>
//                             </div>
//                             <div class="input-group">
//                                 <label for="login-password">Password</label>
//                                 <div class="password-wrapper">
//                                     <input type="password" id="login-password" name="password" placeholder="••••••••" required>
//                                     <button type="button" class="icon-btn" id="toggle-password">
//                                         <svg class="eye-icon" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
//                                             <path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"></path>
//                                             <circle cx="12" cy="12" r="3"></circle>
//                                         </svg>
//                                         <svg class="eye-off-icon hidden" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
//                                             <path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19m-6.72-1.07a3 3 0 1 1-4.24-4.24"></path>
//                                             <line x1="1" y1="1" x2="23" y2="23"></line>
//                                         </svg>
//                                     </button>
//                                 </div>
//                             </div>
//                             <button type="submit" class="login-btn" id="login-btn">
//                                 <span class="btn-text">Login</span>
//                                 <div class="loader hidden"></div>
//                             </button>
//                             <p class="forgot-pass"><a href="forgot_password.html">Forgot Password?</a></p>
//                             <p id="login-error" class="login-error" style="display:none;"></p>
//                         </form>
//                         <div class="footer">
//                             <p>Secure Access Terminal v2.0</p>
//                         </div>
//                     </div>
//                 </div>
//             </div>
//         </div>
//     `;
//     document.getElementById('app-content').innerHTML = content;

//     const form = document.getElementById('login-form');
//     const err = document.getElementById('login-error');
//     const loginBtn = document.getElementById('login-btn');
//     const btnText = loginBtn.querySelector('.btn-text');
//     const loader = loginBtn.querySelector('.loader');
//     const emailInput = document.getElementById('login-email');
//     const passwordInput = document.getElementById('login-password');
//     const robot = document.getElementById('robot');
//     const robotHead = document.getElementById('robot-head-group');
//     const eyes = document.querySelectorAll('.eye');
//     const pupils = document.querySelectorAll('.pupil');

//     // Robot Eye Tracking
//     document.addEventListener('mousemove', (e) => {
//         if (!robotHead) return;
//         const rekt = robot.getBoundingClientRect();
//         const robotHeadX = rekt.left + rekt.width * 0.5;
//         const robotHeadY = rekt.top + rekt.height * 0.3;
//         const mouseX = e.clientX;
//         const mouseY = e.clientY;
//         const angleDeg = angle(mouseX, mouseY, robotHeadX, robotHeadY);
//         const maxDist = 14;
//         const dist = Math.min(distance(mouseX, mouseY, robotHeadX, robotHeadY) / 25, maxDist);
//         const x = Math.cos(angleDeg * Math.PI / 180) * dist;
//         const y = Math.sin(angleDeg * Math.PI / 180) * dist;
//         pupils.forEach(pupil => pupil.setAttribute('transform', `translate(${x}, ${y})`));
//         const headX = Math.max(Math.min((mouseX - window.innerWidth / 2) / 60, 15), -15);
//         const headY = Math.max(Math.min((mouseY - window.innerHeight / 2) / 60, 10), -10);
//         robotHead.setAttribute('transform', `translate(${headX}, ${headY})`);
//     });

//     function angle(cx, cy, ex, ey) {
//         const dy = cy - ey;
//         const dx = cx - ex;
//         return Math.atan2(dy, dx) * 180 / Math.PI;
//     }

//     function distance(x1, y1, x2, y2) {
//         return Math.sqrt(Math.pow(x1 - x2, 2) + Math.pow(y1 - y2, 2));
//     }

//     // Blinking
//     function blink() {
//         if (robot.classList.contains('robot-error') || robot.classList.contains('robot-success')) return;
//         eyes.forEach(eye => eye.classList.add('blink'));
//         setTimeout(() => eyes.forEach(eye => eye.classList.remove('blink')), 150);
//         setTimeout(blink, Math.random() * 4000 + 2000);
//     }
//     setTimeout(blink, 3000);

//     // Mouse Spotlight & 3D Tilt
//     const loginCard = document.querySelector('.login-card');
//     document.addEventListener('mousemove', (e) => {
//         const x = e.clientX;
//         const y = e.clientY;
//         document.body.style.setProperty('--mouse-x', `${x}px`);
//         document.body.style.setProperty('--mouse-y', `${y}px`);
//         if (loginCard) {
//             const rect = loginCard.getBoundingClientRect();
//             const cardX = rect.left + rect.width / 2;
//             const cardY = rect.top + rect.height / 2;
//             const angleX = (y - cardY) / 25;
//             const angleY = (cardX - x) / 25;
//             loginCard.style.transform = `rotateX(${angleX}deg) rotateY(${angleY}deg)`;
//             loginCard.style.setProperty('--border-x', `${x - rect.left}px`);
//             loginCard.style.setProperty('--border-y', `${y - rect.top}px`);
//         }
//     });
//     document.addEventListener('mouseleave', () => {
//         if (loginCard) loginCard.style.transform = 'rotateX(0) rotateY(0)';
//     });

//     // Magnetic Button
//     loginBtn.addEventListener('mousemove', (e) => {
//         const rect = loginBtn.getBoundingClientRect();
//         const x = e.clientX - rect.left - rect.width / 2;
//         const y = e.clientY - rect.top - rect.height / 2;
//         const intensity = 0.08; // softer magnetic effect
//         loginBtn.style.transform = `translate(${x * intensity}px, ${y * intensity}px)`;
//     });
//     loginBtn.addEventListener('mouseleave', () => {
//         loginBtn.style.transform = 'translate(0, 0)';
//     });

//     // Mini Robot
//     const miniRobot = document.getElementById('mini-robot');
//     const emailRegex = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
//     emailInput.addEventListener('input', (e) => {
//         if (emailRegex.test(e.target.value)) {
//             if (!miniRobot.classList.contains('bounce')) {
//                 miniRobot.classList.add('bounce');
//                 setTimeout(() => miniRobot.classList.remove('bounce'), 1000);
//             }
//         }
//     });

//     // Theme Toggle
//     const themeToggle = document.getElementById('theme-toggle');
//     const body = document.body;
//     if (localStorage.getItem('theme') === 'light') {
//         body.classList.add('light-mode');
//     }
//     themeToggle.addEventListener('click', () => {
//         body.classList.toggle('light-mode');
//         robot.classList.add('celebrate');
//         setTimeout(() => robot.classList.remove('celebrate'), 800);
//         localStorage.setItem('theme', body.classList.contains('light-mode') ? 'light' : 'dark');
//     });

//     // Mini Robot Peek
//     const miniEyes = document.querySelectorAll('.mini-eye');
//     const emailWrapper = document.getElementById('email-wrapper');
//     emailInput.addEventListener('focus', () => emailWrapper.classList.add('peek'));
//     emailInput.addEventListener('blur', () => emailWrapper.classList.remove('peek'));

//     // Robot Typing Effect
//     [emailInput, passwordInput].forEach(input => {
//         input.addEventListener('input', (e) => {
//             robot.classList.add('robot-typing');
//             clearTimeout(input.typingTimeout);
//             input.typingTimeout = setTimeout(() => robot.classList.remove('robot-typing'), 500);
//             if (input === emailInput) {
//                 const length = e.target.value.length;
//                 const progress = Math.min(length, 30) / 30;
//                 const currentOffset = -6 + (progress * 12);
//                 miniEyes.forEach(eye => {
//                     const baseCx = eye.classList.contains('left') ? 35 : 65;
//                     eye.setAttribute('cx', baseCx + currentOffset);
//                 });
//             }
//         });
//     });

//     passwordInput.addEventListener('focus', () => robot.classList.add('robot-smile'));
//     passwordInput.addEventListener('blur', () => robot.classList.remove('robot-smile'));

//     // Password Toggle
//     const toggleBtn = document.getElementById('toggle-password');
//     const eyeIcon = document.querySelector('.eye-icon');
//     const eyeOffIcon = document.querySelector('.eye-off-icon');
//     toggleBtn.addEventListener('click', () => {
//         const type = passwordInput.getAttribute('type') === 'password' ? 'text' : 'password';
//         passwordInput.setAttribute('type', type);
//         if (type === 'text') {
//             eyeIcon.classList.add('hidden');
//             eyeOffIcon.classList.remove('hidden');
//         } else {
//             eyeIcon.classList.remove('hidden');
//             eyeOffIcon.classList.add('hidden');
//         }
//     });

//     // Login Logic (PRESERVED)
//     form.addEventListener('submit', async (e) => {
//         e.preventDefault();
//         err.style.display = 'none';
//         const email = emailInput.value.trim();
//         const password = passwordInput.value;

//         if (!email || !password) {
//             err.textContent = 'Email and password are required';
//             err.style.display = 'block';
//             handleError();
//             return;
//         }

//         loginBtn.disabled = true;
//         btnText.classList.add('hidden');
//         loader.classList.remove('hidden');

//         try {
//           const base = API_BASE_URL.replace(/\/$/, '');
//           const res = await fetch(`${base}/api/login`, {
//             method: "POST",
//             headers: { "Content-Type": "application/json" },
//             body: JSON.stringify({ username: email, password }),
//           });
//           const data = await res.json();

//           // IF FIRST LOGIN → FORCE NEW PASSWORD
//           if (data.status === "first_login") {
//             sessionStorage.setItem("pendingUser", email);
//             window.location.href = "/create_new_password.html";
//             return;
//           }

//           // IF ACCOUNT LOCKED
//           if (data.status === "locked") {
//             loginBtn.disabled = false;
//             btnText.classList.remove("hidden");
//             loader.classList.add("hidden");
//             err.textContent = data.message || "Your account is locked. Contact HR or your admin to get your account back.";
//             err.style.display = "block";
//             handleError();
//             return;
//           }

//           // NORMAL ERROR
//           if (!res.ok) {
//             loginBtn.disabled = false;
//             btnText.classList.remove("hidden");
//             loader.classList.add("hidden");
//             err.textContent = data.message || "Login failed";
//             err.style.display = "block";
//             handleError();
//             return;
//           }

//           // NORMAL SUCCESS (existing logic preserved)
//           handleSuccess();

//           const u = data.user || {};
//           const displayName = u.name || u.full_name || u.username || email;
//           const empId = u.employee_id || u.id || u.emp_id || u.email || email;
//           state.user = {
//             name: displayName,
//             initials:
//               String(displayName)
//                 .split(" ")
//                 .map((x) => x[0])
//                 .join("")
//                 .slice(0, 2)
//                 .toUpperCase() || "US",
//             id: empId,
//             email,
//             designation: u.designation || "",
//             is_admin: !!u.is_admin,
//           };
//           state.authenticated = true;
//           try {
//             localStorage.setItem(
//               "auth",
//               JSON.stringify({ authenticated: true, user: state.user })
//             );
//           } catch {}

//           try {
//             const all = await listEmployees(1, 5000);
//             const match = (all.items || []).find(
//               (e) => (e.email || "").toLowerCase() === email.toLowerCase()
//             );
//             if (match && match.employee_id) {
//               state.user.id = match.employee_id;
//               try {
//                 localStorage.setItem(
//                   "auth",
//                   JSON.stringify({ authenticated: true, user: state.user })
//                 );
//               } catch {}
//             }
//           } catch {}

//           startNotificationPolling();

//           setTimeout(() => {
//             const appContent = document.getElementById("app-content");
//             if (appContent) appContent.classList.add("page-exit-anim");
//             setTimeout(() => {
//               window.location.href = "/index.html#/";
//             }, 900);
//           }, 1000);
//         } catch (ex) {
//           loginBtn.disabled = false;
//           btnText.classList.remove('hidden');
//           loader.classList.add('hidden');
//           err.textContent = ex.message || 'Unexpected error';
//           err.style.display = 'block';
//           handleError();
//         }
//     });

//     function handleError() {
//         robot.classList.remove('robot-success');
//         robot.classList.add('robot-error');
//         robot.classList.add('shake');
//         setTimeout(() => robot.classList.remove('shake'), 500);
//         setTimeout(() => robot.classList.remove('robot-error'), 2000);
//     }

//     function handleSuccess() {
//         robot.classList.remove('robot-error');
//         robot.classList.add('robot-success');
//         btnText.textContent = 'Access Granted';
//         btnText.classList.remove('hidden');
//         loader.classList.add('hidden');
//     }
// };

import { state } from "../state.js";
import { listEmployees } from "../features/employeeApi.js";
import { startNotificationPolling } from "../features/notificationApi.js";

import { requestNotificationPermission } from '../features/faceAuthAlert.js';

export const renderLoginPage = () => {
  const content = `
  <button id="theme-toggle" class="theme-toggle" aria-label="Toggle Theme"></button>

  <div class="oa-login-page">
    <!-- Subtle ambient living shine layer (left panel only, pointer-events: none) -->
    <div class="oa-fx-layer" aria-hidden="true">
      <span class="oa-cube-aura"></span>
      <span class="oa-glass-sweep"></span>
      <span class="oa-spark oa-spark-1"></span>
      <span class="oa-spark oa-spark-2"></span>
      <span class="oa-spark oa-spark-3"></span>
      <span class="oa-spark oa-spark-4"></span>
      <span class="oa-spark oa-spark-5"></span>
    </div>

    <div class="oa-login-container">
      <div class="oa-login-card">
        <!-- Brand Header -->
        <div class="oa-brand">
          <div class="oa-brand-mark" aria-hidden="true">
            <svg viewBox="0 0 48 48" fill="none" xmlns="http://www.w3.org/2000/svg">
              <defs>
                <linearGradient id="oa-login-bg" x1="6" y1="2" x2="42" y2="46" gradientUnits="userSpaceOnUse">
                  <stop offset="0%" stop-color="#3272FA" />
                  <stop offset="100%" stop-color="#1547D4" />
                </linearGradient>
                <linearGradient id="oa-login-sheen" x1="24" y1="0" x2="24" y2="24" gradientUnits="userSpaceOnUse">
                  <stop offset="0%" stop-color="#FFFFFF" stop-opacity="0.24" />
                  <stop offset="100%" stop-color="#FFFFFF" stop-opacity="0" />
                </linearGradient>
                <linearGradient id="oa-login-dot" x1="31" y1="9" x2="38" y2="16" gradientUnits="userSpaceOnUse">
                  <stop offset="0%" stop-color="#FBBF24" />
                  <stop offset="100%" stop-color="#F59E0B" />
                </linearGradient>
              </defs>
              <rect width="48" height="48" rx="13.5" fill="url(#oa-login-bg)" />
              <rect x="0.75" y="0.75" width="46.5" height="46.5" rx="12.75" stroke="url(#oa-login-sheen)" stroke-width="1.5" />
              <path d="M26.8 11.4A12.9 12.9 0 1 0 36.6 21.2" stroke="#FFFFFF" stroke-width="3.6" stroke-linecap="round" />
              <circle cx="33.8" cy="14.2" r="3.5" fill="url(#oa-login-dot)" />
              <rect x="17.6" y="19.6" width="4.6" height="8.8" rx="2.3" fill="#FFFFFF" />
              <rect x="25.8" y="19.6" width="4.6" height="8.8" rx="2.3" fill="#FFFFFF" />
            </svg>
          </div>
          <div class="oa-brand-text">
            <h1 class="oa-brand-title"><span class="oa-wm-dark">Office</span><span class="oa-wm-accent">Agent</span><span class="oa-wm-dark">360</span></h1>
          </div>
        </div>

        <!-- Sign In heading -->
        <div class="oa-heading">
          <h2 class="oa-heading-title">Sign In</h2>
          <p class="oa-heading-subtitle">Access your HR workspace</p>
        </div>

        <div class="oa-form-tabs">
          <button type="button" class="tab active" data-tab="login-tab" id="tab-login">Login</button>
          <button type="button" class="tab" data-tab="firstlogin-tab" id="tab-firstlogin" style="display:none">First Login</button>
        </div>

        <!-- LOGIN FORM -->
        <form id="login-form" class="active-tab oa-login-form" autocomplete="off">
          <div class="oa-input-group">
            <div class="oa-input-wrapper" id="email-wrapper">
              <svg class="oa-input-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <rect x="2" y="4" width="20" height="16" rx="2.5"></rect>
                <path d="m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7"></path>
              </svg>
              <input
                type="email"
                id="login-email"
                name="email"
                class="oa-input"
                placeholder="Email address"
                aria-label="Email address"
                required
                autocomplete="off"
              />
            </div>
          </div>

          <div class="oa-input-group">
            <div class="oa-input-wrapper">
              <svg class="oa-input-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <rect x="3" y="11" width="18" height="11" rx="2.5" ry="2.5"></rect>
                <path d="M7 11V7a5 5 0 0 1 10 0v4"></path>
              </svg>
              <input
                type="password"
                id="login-password"
                name="password"
                class="oa-input oa-input-password"
                placeholder="Password"
                aria-label="Password"
                required
              />
              <button type="button" class="oa-eye-btn" id="toggle-password" aria-label="Toggle password visibility">
                <svg class="eye-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
                  <path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7z"></path>
                  <circle cx="12" cy="12" r="3"></circle>
                </svg>
                <svg class="eye-off-icon hidden" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
                  <path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-6.5 0-10-8-10-8a18.45 18.45 0 0 1 5.06-5.94"></path>
                  <path d="M9.9 4.24A9.12 9.12 0 0 1 12 4c6.5 0 10 8 10 8a18.5 18.5 0 0 1-2.16 3.19"></path>
                  <path d="m14.12 14.12a3 3 0 1 1-4.24-4.24"></path>
                  <line x1="1" y1="1" x2="23" y2="23"></line>
                </svg>
              </button>
            </div>
          </div>

          <div class="oa-form-row">
            <label class="oa-remember">
              <input type="checkbox" id="remember-me" class="oa-checkbox" />
              <span class="oa-checkbox-box" aria-hidden="true"></span>
              <span>Remember me</span>
            </label>
            <a class="oa-forgot-link" href="forgot_password.html">Forgot password?</a>
          </div>

          <button type="submit" class="oa-submit-btn" id="login-btn">
            <span class="btn-text oa-btn-content">
              <span>Sign In</span>
              <svg class="oa-btn-arrow" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <line x1="5" y1="12" x2="19" y2="12"></line>
                <polyline points="12 5 19 12 12 19"></polyline>
              </svg>
            </span>
            <div class="loader hidden"></div>
          </button>

          <p id="login-error" class="oa-login-error" style="display:none;"></p>
        </form>

        <!-- FIRST LOGIN FORM (kept for logic) -->
        <form id="firstlogin-form" class="hidden-tab oa-login-form" novalidate autocomplete="off">
          <input type="hidden" id="fl-username" name="fl-username" value="">

          <div id="fl-step2">
            <div class="oa-input-group">
              <label for="fl-new-password" class="oa-field-label">New Password</label>
              <div class="oa-input-wrapper">
                <svg class="oa-input-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                  <rect x="3" y="11" width="18" height="11" rx="2.5" ry="2.5"></rect>
                  <path d="M7 11V7a5 5 0 0 1 10 0v4"></path>
                </svg>
                <input type="password" id="fl-new-password" name="fl-new-password" class="oa-input oa-input-password" placeholder="New password" disabled required>
                <button type="button" class="oa-eye-btn" id="toggle-fl-new" aria-label="Toggle new password visibility">
                  <svg class="eye-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
                    <path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7z"></path>
                    <circle cx="12" cy="12" r="3"></circle>
                  </svg>
                </button>
              </div>
              <p id="fl-strength" class="oa-strength"></p>
            </div>

            <div class="oa-input-group">
              <label for="fl-confirm-password" class="oa-field-label">Confirm Password</label>
              <div class="oa-input-wrapper">
                <svg class="oa-input-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                  <rect x="3" y="11" width="18" height="11" rx="2.5" ry="2.5"></rect>
                  <path d="M7 11V7a5 5 0 0 1 10 0v4"></path>
                </svg>
                <input type="password" id="fl-confirm-password" name="fl-confirm-password" class="oa-input oa-input-password" placeholder="Confirm password" disabled required>
                <button type="button" class="oa-eye-btn" id="toggle-fl-confirm" aria-label="Toggle confirm password visibility">
                  <svg class="eye-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
                    <path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7z"></path>
                    <circle cx="12" cy="12" r="3"></circle>
                  </svg>
                </button>
              </div>
              <p id="fl-confirm-msg" class="oa-strength"></p>
            </div>

            <div class="oa-firstlogin-actions">
              <button type="button" id="fl-create-btn" class="oa-submit-btn" disabled>Create New Password</button>
              <div id="fl-step2-msg" class="oa-muted-text"></div>
            </div>
          </div>
          <p class="oa-muted-text oa-small-note">This appears for first-time logins using a default password.</p>
        </form>
      </div>
    </div>
  </div>

  <!-- Fullscreen crisp vector OfficeAgent360 launch animation overlay -->
  <div id="oa-login-loader-overlay" class="oa-loader-overlay" aria-hidden="true">
    <div class="oa-aurora oa-aurora-1"></div>
    <div class="oa-aurora oa-aurora-2"></div>
    <div class="oa-aurora oa-aurora-3"></div>

    <div class="oa-launch-stage">
      <div class="oa-icon-orbit-wrap">
        <!-- Expanding halo ripples -->
        <span class="oa-ripple oa-ripple-1"></span>
        <span class="oa-ripple oa-ripple-2"></span>

        <!-- Rotating gradient orbital ring -->
        <svg class="oa-orbit-ring" viewBox="0 0 180 180" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
          <defs>
            <linearGradient id="oa-orbit-grad" x1="0" y1="0" x2="180" y2="180" gradientUnits="userSpaceOnUse">
              <stop offset="0%" stop-color="#2563EB" stop-opacity="0.7" />
              <stop offset="50%" stop-color="#7C3AED" stop-opacity="0.25" />
              <stop offset="100%" stop-color="#F59E0B" stop-opacity="0.65" />
            </linearGradient>
          </defs>
          <circle cx="90" cy="90" r="76" stroke="url(#oa-orbit-grad)" stroke-width="1.5" stroke-dasharray="140 90 48 60" stroke-linecap="round" />
          <circle cx="166" cy="90" r="4" fill="#2563EB" />
          <circle cx="14" cy="90" r="3" fill="#F59E0B" />
        </svg>

        <!-- Hero animated OfficeAgent360 squircle icon -->
        <div class="oa-hero-badge">
          <svg class="oa-hero-svg" viewBox="0 0 48 48" fill="none" xmlns="http://www.w3.org/2000/svg">
            <defs>
              <linearGradient id="oa-hero-bg" x1="6" y1="2" x2="42" y2="46" gradientUnits="userSpaceOnUse">
                <stop offset="0%" stop-color="#3B82F6" />
                <stop offset="48%" stop-color="#2563EB" />
                <stop offset="100%" stop-color="#1547D4" />
              </linearGradient>
              <linearGradient id="oa-hero-sheen" x1="24" y1="0" x2="24" y2="24" gradientUnits="userSpaceOnUse">
                <stop offset="0%" stop-color="#FFFFFF" stop-opacity="0.30" />
                <stop offset="100%" stop-color="#FFFFFF" stop-opacity="0" />
              </linearGradient>
              <linearGradient id="oa-hero-dot" x1="30" y1="8" x2="38" y2="17" gradientUnits="userSpaceOnUse">
                <stop offset="0%" stop-color="#FCD34D" />
                <stop offset="100%" stop-color="#F59E0B" />
              </linearGradient>
              <clipPath id="oa-hero-clip">
                <rect width="48" height="48" rx="13.5" />
              </clipPath>
            </defs>
            <g clip-path="url(#oa-hero-clip)">
              <rect width="48" height="48" rx="13.5" fill="url(#oa-hero-bg)" />
              <rect x="0.75" y="0.75" width="46.5" height="46.5" rx="12.75" stroke="url(#oa-hero-sheen)" stroke-width="1.5" />
              <!-- Diagonal light sweep -->
              <rect class="oa-hero-sweep" x="-28" y="-12" width="16" height="72" fill="#FFFFFF" fill-opacity="0.22" transform="rotate(25 24 24)" />
              <!-- 360° open arc drawing itself in -->
              <path class="oa-hero-arc" d="M26.8 11.4A12.9 12.9 0 1 0 36.6 21.2" stroke="#FFFFFF" stroke-width="3.6" stroke-linecap="round" />
              <!-- Amber agent dot -->
              <circle class="oa-hero-dot" cx="33.8" cy="14.2" r="3.6" fill="url(#oa-hero-dot)" />
              <!-- Friendly AI-agent pill eyes -->
              <g class="oa-hero-eyes">
                <rect x="17.6" y="19.6" width="4.6" height="8.8" rx="2.3" fill="#FFFFFF" />
                <rect x="25.8" y="19.6" width="4.6" height="8.8" rx="2.3" fill="#FFFFFF" />
              </g>
            </g>
          </svg>
        </div>
      </div>

      <!-- Wordmark reveal -->
      <div class="oa-launch-wordmark">
        <span class="oa-wm-dark">Office</span><span class="oa-wm-accent">Agent</span><span class="oa-wm-dark">360</span>
      </div>

      <!-- Dynamic status label -->
      <p id="oa-launch-status" class="oa-launch-status">Signing you in&hellip;</p>

      <!-- Sleek progress beam -->
      <div class="oa-launch-progress">
        <div class="oa-launch-progress-bar"></div>
      </div>
    </div>
  </div>

  <!-- Hidden robot to keep existing logic intact -->
  <svg id="robot" viewBox="0 0 10 10" style="display:none" xmlns="http://www.w3.org/2000/svg">
    <g id="robot-group">
      <g id="robot-head-group">
        <g id="eyes">
          <rect class="eye-shape" width="1" height="1" />
          <rect class="pupil" width="0.5" height="0.5" />
        </g>
        <path id="mouth" d="" />
      </g>
    </g>
  </svg>

  <style>
    *, *::before, *::after {
      box-sizing: border-box;
    }

    html, body {
      margin: 0;
      padding: 0;
      min-height: 100%;
      width: 100%;
      font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
      color: #111827;
      -webkit-font-smoothing: antialiased;
      -moz-osx-font-smoothing: grayscale;
    }

    .hidden {
      display: none !important;
    }

    .hidden-tab {
      display: none !important;
    }

    .active-tab {
      display: block;
    }

    .page-exit-anim {
      opacity: 0;
      transition: opacity 0.55s ease;
    }

    .oa-login-page {
      min-height: 100vh;
      width: 100%;
      background-color: #ffffff;
      background-image: url('/new2-login-bg.png');
      background-size: cover;
      background-position: left center;
      background-repeat: no-repeat;
      display: flex;
      align-items: center;
      justify-content: flex-end;
      padding: 32px 0 32px 24px;
      position: relative;
      overflow-x: hidden;
    }

    .oa-login-container {
      width: 39.5%;
      min-width: 380px;
      max-width: 620px;
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 24px 48px;
      position: relative;
      z-index: 2;
    }

    /* ---- Subtle Ambient Living Shine Layer (Full-viewport, zero hard clip edge) ---- */
    .oa-fx-layer {
      position: fixed;
      inset: 0;
      width: 100%;
      pointer-events: none;
      overflow: hidden;
      z-index: 1;
    }

    /* Soft breathing halo around the 3D glass cube */
    .oa-cube-aura {
      position: absolute;
      left: 46%;
      top: 52%;
      width: 360px;
      height: 360px;
      transform: translate(-50%, -50%);
      border-radius: 50%;
      background: radial-gradient(
        circle,
        rgba(165, 195, 255, 0.24) 0%,
        rgba(124, 96, 255, 0.14) 38%,
        rgba(99, 102, 241, 0) 72%
      );
      mix-blend-mode: screen;
      animation: oa-aura-breathe 7.5s ease-in-out infinite;
    }

    /* Whisper-subtle diagonal glass light sweep across full viewport (no hard seam) */
    .oa-glass-sweep {
      position: absolute;
      top: -35%;
      left: -40%;
      width: 28%;
      height: 170%;
      background: linear-gradient(
        90deg,
        rgba(255, 255, 255, 0) 0%,
        rgba(255, 255, 255, 0.085) 48%,
        rgba(210, 224, 255, 0.04) 62%,
        rgba(255, 255, 255, 0) 100%
      );
      transform: skewX(-22deg) translateX(0);
      animation: oa-panel-sweep 11s cubic-bezier(0.37, 0, 0.63, 1) infinite;
    }

    /* Tiny drifting translucent starlight motes */
    .oa-spark {
      position: absolute;
      border-radius: 50%;
      background: radial-gradient(circle, rgba(255, 255, 255, 0.92) 0%, rgba(191, 219, 254, 0.4) 55%, transparent 100%);
      box-shadow: 0 0 10px rgba(191, 219, 254, 0.55);
      opacity: 0;
    }

    .oa-spark-1 { width: 4px; height: 4px; left: 13%; bottom: 18%; animation: oa-spark-rise 9s ease-in-out 0.4s infinite; }
    .oa-spark-2 { width: 3px; height: 3px; left: 28%; bottom: 12%; animation: oa-spark-rise 11s ease-in-out 2.2s infinite; }
    .oa-spark-3 { width: 5px; height: 5px; left: 38%; bottom: 26%; animation: oa-spark-rise 8.5s ease-in-out 1.1s infinite; }
    .oa-spark-4 { width: 3px; height: 3px; left: 49%; bottom: 34%; animation: oa-spark-rise 10.5s ease-in-out 3.8s infinite; }
    .oa-spark-5 { width: 4px; height: 4px; left: 21%; bottom: 38%; animation: oa-spark-rise 12s ease-in-out 5.0s infinite; }

    /* Right-side logo badge subtle glass sheen */
    .oa-brand-mark {
      position: relative;
      overflow: hidden;
    }

    .oa-brand-mark::after {
      content: "";
      position: absolute;
      top: -40%;
      left: -120%;
      width: 65%;
      height: 180%;
      background: linear-gradient(
        90deg,
        rgba(255, 255, 255, 0) 0%,
        rgba(255, 255, 255, 0.42) 50%,
        rgba(255, 255, 255, 0) 100%
      );
      transform: skewX(-24deg);
      pointer-events: none;
      animation: oa-btn-sheen 6.5s ease-in-out 1.2s infinite;
    }

    /* Sign In button subtle shimmer sweep */
    .oa-submit-btn {
      position: relative;
      overflow: hidden;
    }

    .oa-submit-btn::after {
      content: "";
      position: absolute;
      top: -20%;
      left: -110%;
      width: 45%;
      height: 140%;
      background: linear-gradient(
        90deg,
        rgba(255, 255, 255, 0) 0%,
        rgba(255, 255, 255, 0.24) 50%,
        rgba(255, 255, 255, 0) 100%
      );
      transform: skewX(-24deg);
      pointer-events: none;
      animation: oa-btn-sheen 8s ease-in-out 2.5s infinite;
    }

    .oa-submit-btn:hover::after {
      animation: oa-btn-sheen-fast 0.85s ease forwards;
    }

    /* Crisp staggered entrance for form elements */
    .oa-brand,
    .oa-heading,
    .oa-login-form .oa-input-group,
    .oa-login-form .oa-form-row,
    .oa-login-form .oa-submit-btn {
      animation: oa-form-enter 0.6s cubic-bezier(0.22, 1, 0.36, 1) both;
    }
    .oa-brand { animation-delay: 0.04s; }
    .oa-heading { animation-delay: 0.10s; }
    .oa-login-form .oa-input-group:nth-of-type(1) { animation-delay: 0.16s; }
    .oa-login-form .oa-input-group:nth-of-type(2) { animation-delay: 0.22s; }
    .oa-login-form .oa-form-row { animation-delay: 0.28s; }
    .oa-login-form .oa-submit-btn { animation-delay: 0.34s; }

    @keyframes oa-aura-breathe {
      0%, 100% { transform: translate(-50%, -50%) scale(0.94); opacity: 0.68; }
      50% { transform: translate(-50%, -50%) scale(1.08); opacity: 1; }
    }

    @keyframes oa-panel-sweep {
      0% { transform: skewX(-22deg) translateX(0); opacity: 0; }
      10% { opacity: 1; }
      48% { transform: skewX(-22deg) translateX(520%); opacity: 0.9; }
      56%, 100% { transform: skewX(-22deg) translateX(520%); opacity: 0; }
    }

    @keyframes oa-spark-rise {
      0% { transform: translateY(0) scale(0.6); opacity: 0; }
      20% { opacity: 0.72; }
      80% { opacity: 0.35; }
      100% { transform: translateY(-170px) scale(1.1); opacity: 0; }
    }

    @keyframes oa-btn-sheen {
      0%, 62% { left: -120%; opacity: 0; }
      72% { opacity: 1; }
      100% { left: 165%; opacity: 0; }
    }

    @keyframes oa-btn-sheen-fast {
      0% { left: -110%; opacity: 0; }
      20% { opacity: 1; }
      100% { left: 165%; opacity: 0; }
    }

    @keyframes oa-form-enter {
      from { opacity: 0; transform: translateY(10px); }
      to { opacity: 1; transform: translateY(0); }
    }

    @media (max-width: 920px) {
      .oa-fx-layer { width: 100%; }
      .oa-cube-aura { left: 50%; }
    }

    @media (prefers-reduced-motion: reduce) {
      .oa-cube-aura,
      .oa-glass-sweep,
      .oa-spark,
      .oa-brand-mark::after,
      .oa-submit-btn::after,
      .oa-brand,
      .oa-heading,
      .oa-login-form .oa-input-group,
      .oa-login-form .oa-form-row,
      .oa-login-form .oa-submit-btn {
        animation: none !important;
      }
    }

    .oa-login-card {
      width: 100%;
      max-width: 392px;
      background: transparent;
      border: none;
      border-radius: 0;
      padding: 0;
      box-shadow: none;
    }

    /* Brand header */
    .oa-brand {
      display: flex;
      align-items: center;
      justify-content: flex-start;
      gap: 12px;
      margin-bottom: 48px;
    }

    .oa-brand-mark {
      width: 44px;
      height: 44px;
      flex-shrink: 0;
      display: flex;
      align-items: center;
      justify-content: center;
      border-radius: 12px;
      box-shadow:
        0 6px 16px rgba(37, 99, 235, 0.22),
        0 2px 4px rgba(15, 23, 42, 0.08);
    }

    .oa-brand-mark svg {
      width: 100%;
      height: 100%;
      display: block;
      border-radius: 12px;
    }

    .oa-brand-text {
      text-align: left;
    }

    .oa-brand-title {
      margin: 0;
      font-family: 'Plus Jakarta Sans', 'Inter', sans-serif;
      font-size: 25px;
      font-weight: 800;
      letter-spacing: -0.03em;
      line-height: 1.1;
      color: #0b1224;
      white-space: nowrap;
    }

    .oa-wm-dark {
      color: #0b1224;
    }

    .oa-wm-accent {
      color: #2563eb;
    }

    /* Sign In heading */
    .oa-heading {
      text-align: left;
      margin-bottom: 28px;
    }

    .oa-heading-title {
      margin: 0;
      font-family: 'Plus Jakarta Sans', 'Inter', sans-serif;
      font-size: 30px;
      font-weight: 800;
      letter-spacing: -0.025em;
      line-height: 1.15;
      color: #0f172a;
    }

    .oa-heading-subtitle {
      margin: 7px 0 0;
      font-size: 14.5px;
      font-weight: 400;
      color: #64748b;
      line-height: 1.35;
    }

    .oa-form-tabs {
      display: none;
    }

    .oa-login-form {
      width: 100%;
      text-align: left;
    }

    .oa-input-group {
      margin-bottom: 16px;
    }

    .oa-field-label {
      display: block;
      font-size: 13px;
      font-weight: 600;
      color: #334155;
      margin-bottom: 6px;
    }

    .oa-input-wrapper {
      position: relative;
      width: 100%;
    }

    .oa-input-icon {
      position: absolute;
      left: 15px;
      top: 50%;
      transform: translateY(-50%);
      width: 18px;
      height: 18px;
      color: #475569;
      pointer-events: none;
      z-index: 2;
      transition: color 0.18s ease;
    }

    .oa-input-wrapper:focus-within .oa-input-icon {
      color: #5334bc;
    }

    .oa-input {
      width: 100%;
      height: 48px;
      padding: 0 16px 0 44px;
      border-radius: 10px;
      border: 1px solid #d7dce8;
      background: #f4f5fb;
      font-family: inherit;
      font-size: 14px;
      font-weight: 400;
      color: #0f172a;
      transition: border-color 0.18s ease, box-shadow 0.18s ease, background-color 0.18s ease;
    }

    .oa-input-password {
      padding-right: 44px;
    }

    .oa-input::placeholder {
      color: #6b7280;
    }

    .oa-input:hover {
      border-color: #a8b2c5;
    }

    .oa-input:focus {
      outline: none;
      background: #ffffff;
      border-color: #5b38c9;
      box-shadow: 0 0 0 3px rgba(91, 56, 201, 0.14);
    }

    .oa-input:disabled {
      opacity: 0.6;
      cursor: not-allowed;
    }

    .oa-eye-btn {
      position: absolute;
      right: 10px;
      top: 50%;
      transform: translateY(-50%);
      width: 30px;
      height: 30px;
      padding: 0;
      background: transparent;
      border: none;
      border-radius: 6px;
      cursor: pointer;
      color: #374151;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      z-index: 2;
      transition: color 0.15s ease;
    }

    .oa-eye-btn:hover,
    .oa-eye-btn:focus-visible {
      color: #0f172a;
      background: transparent;
      outline: none;
    }

    .oa-eye-btn svg {
      width: 18px;
      height: 18px;
    }

    /* Remember me & Forgot password row */
    .oa-form-row {
      display: flex;
      align-items: center;
      justify-content: space-between;
      margin: 14px 0 22px;
      font-size: 13px;
    }

    .oa-remember {
      display: inline-flex;
      align-items: center;
      gap: 9px;
      cursor: pointer;
      user-select: none;
      color: #1f2937;
      font-weight: 400;
      position: relative;
    }

    .oa-checkbox {
      position: absolute;
      opacity: 0;
      width: 0;
      height: 0;
      margin: 0;
    }

    .oa-checkbox-box {
      width: 16px;
      height: 16px;
      border-radius: 4px;
      border: 1.5px solid #475569;
      background: #ffffff;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      flex-shrink: 0;
      transition: background-color 0.15s ease, border-color 0.15s ease, box-shadow 0.15s ease;
    }

    .oa-checkbox-box::after {
      content: "";
      width: 4.5px;
      height: 8.5px;
      border: solid #ffffff;
      border-width: 0 2px 2px 0;
      transform: rotate(45deg) translate(-0.5px, -1px) scale(0);
      transition: transform 0.12s ease;
    }

    .oa-checkbox:checked + .oa-checkbox-box {
      background: #5334bc;
      border-color: #5334bc;
    }

    .oa-checkbox:checked + .oa-checkbox-box::after {
      transform: rotate(45deg) translate(-0.5px, -1px) scale(1);
    }

    .oa-checkbox:focus-visible + .oa-checkbox-box {
      box-shadow: 0 0 0 3px rgba(91, 56, 201, 0.22);
    }

    .oa-forgot-link {
      color: #4b2eb8;
      font-weight: 500;
      text-decoration: none;
      text-underline-offset: 2px;
      transition: color 0.15s ease;
    }

    .oa-forgot-link:hover {
      color: #361d94;
      text-decoration: underline;
    }

    /* Primary Sign In button */
    .oa-submit-btn {
      width: 100%;
      height: 48px;
      padding: 0 20px;
      border: none;
      border-radius: 9px;
      background: linear-gradient(90deg, #4b31a8 0%, #5236b8 50%, #492fa3 100%);
      color: #ffffff;
      font-family: inherit;
      font-size: 14.5px;
      font-weight: 600;
      letter-spacing: 0.01em;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      box-shadow: 0 6px 18px rgba(73, 47, 163, 0.22);
      transition: transform 0.16s ease, box-shadow 0.16s ease, filter 0.16s ease;
    }

    .oa-submit-btn:hover:not(:disabled) {
      filter: brightness(1.06);
      transform: translateY(-1px);
      box-shadow: 0 12px 26px rgba(79, 50, 184, 0.34);
    }

    .oa-submit-btn:active:not(:disabled) {
      transform: translateY(0);
    }

    .oa-submit-btn:disabled {
      opacity: 0.65;
      cursor: not-allowed;
    }

    .oa-btn-content {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 8px;
    }

    .oa-btn-arrow {
      width: 17px;
      height: 17px;
      transition: transform 0.16s ease;
    }

    .oa-submit-btn:hover:not(:disabled) .oa-btn-arrow {
      transform: translateX(3px);
    }

    .loader {
      width: 18px;
      height: 18px;
      border: 2.5px solid rgba(255, 255, 255, 0.35);
      border-top-color: #ffffff;
      border-radius: 50%;
      animation: oa-spin 0.75s linear infinite;
    }

    @keyframes oa-spin {
      to { transform: rotate(360deg); }
    }

    .oa-login-error {
      margin: 12px 0 0;
      padding: 9px 12px;
      border-radius: 8px;
      background: #fef2f2;
      border: 1px solid #fecaca;
      color: #b91c1c;
      text-align: center;
      font-size: 13px;
      line-height: 1.4;
    }

    /* Fullscreen crisp vector OfficeAgent360 launch animation overlay */
    .oa-loader-overlay {
      position: fixed;
      inset: 0;
      z-index: 9999;
      background: linear-gradient(135deg, #f8faff 0%, #f1f4ff 50%, #f5f0ff 100%);
      display: flex;
      align-items: center;
      justify-content: center;
      opacity: 0;
      visibility: hidden;
      pointer-events: none;
      overflow: hidden;
      transition: opacity 0.38s cubic-bezier(0.22, 1, 0.36, 1), visibility 0.38s ease;
    }

    .oa-loader-overlay.is-visible {
      opacity: 1;
      visibility: visible;
      pointer-events: auto;
    }

    .oa-loader-overlay.is-success .oa-launch-stage {
      transform: scale(1.04);
    }

    .oa-loader-overlay.is-success .oa-launch-progress-bar {
      width: 100%;
      animation: none;
      transition: width 0.45s cubic-bezier(0.22, 1, 0.36, 1);
      background: linear-gradient(90deg, #2563eb 0%, #4f46e5 55%, #10b981 100%);
    }

    .oa-loader-overlay.is-success .oa-launch-status {
      color: #1d4ed8;
    }

    /* Ambient floating aurora blobs */
    .oa-aurora {
      position: absolute;
      border-radius: 50%;
      filter: blur(72px);
      pointer-events: none;
      opacity: 0.7;
    }

    .oa-aurora-1 {
      width: 460px;
      height: 460px;
      top: -120px;
      left: 12%;
      background: radial-gradient(circle, rgba(59, 130, 246, 0.32), transparent 70%);
      animation: oa-drift-1 6s ease-in-out infinite alternate;
    }

    .oa-aurora-2 {
      width: 480px;
      height: 480px;
      bottom: -140px;
      right: 12%;
      background: radial-gradient(circle, rgba(124, 58, 237, 0.28), transparent 70%);
      animation: oa-drift-2 7s ease-in-out infinite alternate;
    }

    .oa-aurora-3 {
      width: 300px;
      height: 300px;
      top: 42%;
      left: 52%;
      transform: translate(-50%, -50%);
      background: radial-gradient(circle, rgba(245, 158, 11, 0.16), transparent 70%);
      animation: oa-pulse-soft 3.5s ease-in-out infinite;
    }

    .oa-launch-stage {
      position: relative;
      z-index: 2;
      display: flex;
      flex-direction: column;
      align-items: center;
      text-align: center;
      transition: transform 0.55s cubic-bezier(0.22, 1, 0.36, 1);
    }

    .oa-icon-orbit-wrap {
      position: relative;
      width: 180px;
      height: 180px;
      display: flex;
      align-items: center;
      justify-content: center;
      margin-bottom: 20px;
    }

    .oa-ripple {
      position: absolute;
      width: 96px;
      height: 96px;
      border-radius: 28px;
      border: 1.5px solid rgba(37, 99, 235, 0.32);
      opacity: 0;
    }

    .oa-loader-overlay.is-visible .oa-ripple-1 {
      animation: oa-ripple-out 2.2s cubic-bezier(0.16, 1, 0.3, 1) infinite;
    }

    .oa-loader-overlay.is-visible .oa-ripple-2 {
      animation: oa-ripple-out 2.2s cubic-bezier(0.16, 1, 0.3, 1) 1.1s infinite;
    }

    .oa-orbit-ring {
      position: absolute;
      inset: 0;
      width: 100%;
      height: 100%;
      opacity: 0;
    }

    .oa-loader-overlay.is-visible .oa-orbit-ring {
      opacity: 1;
      animation: oa-orbit-spin 4.8s linear infinite;
      transition: opacity 0.5s ease;
    }

    .oa-hero-badge {
      position: relative;
      z-index: 3;
      width: 92px;
      height: 92px;
      border-radius: 26px;
      box-shadow:
        0 20px 44px rgba(37, 99, 235, 0.30),
        0 6px 16px rgba(15, 23, 42, 0.10);
      transform: scale(0.72);
      opacity: 0;
    }

    .oa-loader-overlay.is-visible .oa-hero-badge {
      animation:
        oa-badge-pop 0.65s cubic-bezier(0.34, 1.56, 0.64, 1) forwards,
        oa-badge-float 2.8s ease-in-out 0.65s infinite;
    }

    .oa-hero-svg {
      width: 100%;
      height: 100%;
      display: block;
      border-radius: 26px;
    }

    .oa-hero-arc {
      stroke-dasharray: 82;
      stroke-dashoffset: 82;
    }

    .oa-loader-overlay.is-visible .oa-hero-arc {
      animation: oa-arc-draw 0.85s cubic-bezier(0.22, 1, 0.36, 1) 0.18s forwards;
    }

    .oa-hero-dot {
      transform-origin: 33.8px 14.2px;
      transform: scale(0);
    }

    .oa-loader-overlay.is-visible .oa-hero-dot {
      animation: oa-dot-pop 0.45s cubic-bezier(0.34, 1.56, 0.64, 1) 0.68s forwards;
    }

    .oa-hero-eyes {
      transform-origin: 24px 24px;
    }

    .oa-loader-overlay.is-visible .oa-hero-eyes {
      animation: oa-eyes-blink 3.2s ease-in-out 0.85s infinite;
    }

    .oa-hero-sweep {
      transform-box: fill-box;
      transform: translateX(-20px) rotate(25deg);
    }

    .oa-loader-overlay.is-visible .oa-hero-sweep {
      animation: oa-sheen-sweep 2.2s ease-in-out 0.45s infinite;
    }

    .oa-launch-wordmark {
      font-family: 'Plus Jakarta Sans', 'Inter', sans-serif;
      font-size: 32px;
      font-weight: 800;
      letter-spacing: -0.03em;
      line-height: 1.1;
      opacity: 0;
      transform: translateY(10px);
    }

    .oa-loader-overlay.is-visible .oa-launch-wordmark {
      animation: oa-rise-in 0.55s cubic-bezier(0.22, 1, 0.36, 1) 0.25s forwards;
    }

    .oa-launch-status {
      margin: 10px 0 22px;
      font-size: 14px;
      font-weight: 500;
      color: #64748b;
      letter-spacing: 0.01em;
      opacity: 0;
      transform: translateY(8px);
      transition: color 0.3s ease;
    }

    .oa-loader-overlay.is-visible .oa-launch-status {
      animation: oa-rise-in 0.55s cubic-bezier(0.22, 1, 0.36, 1) 0.38s forwards;
    }

    .oa-launch-progress {
      width: 220px;
      height: 4px;
      border-radius: 999px;
      background: rgba(37, 99, 235, 0.12);
      overflow: hidden;
      position: relative;
      opacity: 0;
    }

    .oa-loader-overlay.is-visible .oa-launch-progress {
      animation: oa-rise-in 0.45s ease 0.45s forwards;
    }

    .oa-launch-progress-bar {
      position: absolute;
      top: 0;
      left: 0;
      height: 100%;
      width: 42%;
      border-radius: 999px;
      background: linear-gradient(90deg, #2563eb 0%, #7c3aed 55%, #f59e0b 100%);
      animation: oa-progress-glide 1.35s cubic-bezier(0.4, 0, 0.2, 1) infinite;
    }

    @keyframes oa-badge-pop {
      0% { transform: scale(0.65); opacity: 0; }
      100% { transform: scale(1); opacity: 1; }
    }

    @keyframes oa-badge-float {
      0%, 100% { transform: translateY(0) scale(1); }
      50% { transform: translateY(-6px) scale(1.02); }
    }

    @keyframes oa-arc-draw {
      to { stroke-dashoffset: 0; }
    }

    @keyframes oa-dot-pop {
      0% { transform: scale(0); }
      100% { transform: scale(1); }
    }

    @keyframes oa-eyes-blink {
      0%, 42%, 48%, 100% { transform: scaleY(1); }
      45% { transform: scaleY(0.18); }
    }

    @keyframes oa-sheen-sweep {
      0% { transform: translateX(-34px) rotate(25deg); opacity: 0; }
      30% { opacity: 1; }
      65%, 100% { transform: translateX(76px) rotate(25deg); opacity: 0; }
    }

    @keyframes oa-orbit-spin {
      from { transform: rotate(0deg); }
      to { transform: rotate(360deg); }
    }

    @keyframes oa-ripple-out {
      0% { transform: scale(0.95); opacity: 0.6; }
      100% { transform: scale(1.95); opacity: 0; }
    }

    @keyframes oa-rise-in {
      from { opacity: 0; transform: translateY(10px); }
      to { opacity: 1; transform: translateY(0); }
    }

    @keyframes oa-progress-glide {
      0% { transform: translateX(-110%); }
      100% { transform: translateX(260%); }
    }

    @keyframes oa-drift-1 {
      from { transform: translate(0, 0) scale(1); }
      to { transform: translate(40px, 30px) scale(1.08); }
    }

    @keyframes oa-drift-2 {
      from { transform: translate(0, 0) scale(1); }
      to { transform: translate(-36px, -28px) scale(1.1); }
    }

    @keyframes oa-pulse-soft {
      0%, 100% { transform: translate(-50%, -50%) scale(0.95); opacity: 0.55; }
      50% { transform: translate(-50%, -50%) scale(1.12); opacity: 0.85; }
    }

    /* First login helpers */
    .oa-strength {
      margin: 5px 0 0;
      font-size: 12px;
      line-height: 1.35;
    }

    .oa-firstlogin-actions {
      display: flex;
      flex-direction: column;
      gap: 10px;
      margin-top: 8px;
    }

    .oa-muted-text {
      color: #64748b;
      font-size: 12.5px;
      line-height: 1.4;
    }

    .oa-small-note {
      margin: 14px 0 0;
      text-align: center;
    }

    .theme-toggle {
      display: none;
    }

    #robot {
      display: none;
    }

    /* Responsive adjustments */
    @media (max-width: 1180px) {
      .oa-login-container {
        width: 42%;
        padding: 24px 36px;
      }
      .oa-login-card {
        max-width: 360px;
      }
    }

    @media (max-width: 920px) {
      .oa-login-page {
        justify-content: center;
        background-position: center center;
        padding: 24px 20px;
      }
      .oa-login-container {
        width: 100%;
        min-width: 0;
        max-width: 440px;
        padding: 0;
      }
      .oa-login-card {
        max-width: 100%;
        background: rgba(255, 255, 255, 0.96);
        backdrop-filter: blur(20px);
        -webkit-backdrop-filter: blur(20px);
        border: 1px solid rgba(255, 255, 255, 0.98);
        border-radius: 24px;
        padding: 40px 32px 36px;
        box-shadow: 0 24px 60px rgba(15, 23, 42, 0.18);
      }
    }

    @media (max-width: 480px) {
      .oa-login-card {
        padding: 32px 24px 28px;
        border-radius: 20px;
      }
      .oa-brand {
        margin-bottom: 32px;
        gap: 10px;
      }
      .oa-brand-mark {
        width: 40px;
        height: 40px;
      }
      .oa-brand-title {
        font-size: 22px;
      }
      .oa-heading-title {
        font-size: 26px;
      }
    }
  </style>
  `;

  document.getElementById("app-content").innerHTML = content;

  // ---------- DOM refs (kept your variable names) ----------
  const form = document.getElementById("login-form");
  const err = document.getElementById("login-error");
  const loginBtn = document.getElementById("login-btn");
  const btnText = loginBtn.querySelector(".btn-text");
  const loader = loginBtn.querySelector(".loader");
  const emailInput = document.getElementById("login-email");
  const passwordInput = document.getElementById("login-password");
  const rememberMeInput = document.getElementById("remember-me");

  try {
    if (rememberMeInput) {
      rememberMeInput.checked = localStorage.getItem("remember_me") === "true";
    }
    // Optional iframe showcase prefill when opened with ?demo=1
    const params = new URLSearchParams(window.location.search);
    if (params.get("demo") === "1") {
      if (emailInput && !emailInput.value) emailInput.value = "vtabpublicuser@gmail.com";
      if (passwordInput && !passwordInput.value) passwordInput.value = "Demo@123";
    }
  } catch {}

  const persistAuthState = (authPayload, roleValue, extra = {}) => {
    const usePersistentStorage = !!rememberMeInput?.checked;
    const primaryStorage = usePersistentStorage ? localStorage : sessionStorage;
    const secondaryStorage = usePersistentStorage ? sessionStorage : localStorage;

    try { secondaryStorage.removeItem("auth"); } catch {}
    try { secondaryStorage.removeItem("role"); } catch {}
    try { secondaryStorage.removeItem("auth_version"); } catch {}
    try { secondaryStorage.removeItem("login_date"); } catch {}
    try { secondaryStorage.removeItem("auth_session_started_at"); } catch {}

    try { primaryStorage.setItem("auth", JSON.stringify(authPayload)); } catch {}
    try { primaryStorage.setItem("role", roleValue); } catch {}
    try { primaryStorage.setItem("auth_version", "2026-02-27-identity-fix"); } catch {}
    try {
      const _istOff = 5.5 * 60 * 60 * 1000;
      primaryStorage.setItem("login_date", new Date(Date.now() + (new Date().getTimezoneOffset() * 60000) + _istOff).toISOString().slice(0, 10));
    } catch {}
    try { primaryStorage.setItem("auth_session_started_at", new Date().toISOString()); } catch {}
    try { localStorage.setItem("remember_me", usePersistentStorage ? "true" : "false"); } catch {}

    if (extra?.authToken) {
      try { primaryStorage.setItem("authToken", extra.authToken); } catch {}
      try { secondaryStorage.removeItem("authToken"); } catch {}
    }
    if (typeof extra?.faceVerified !== "undefined") {
      try { localStorage.setItem("face_verified", extra.faceVerified ? "true" : "false"); } catch {}
    }
  };

  // Guard to prevent double form submission
  let isSubmitting = false;
  let firstLoginPass = "";

  // first-login simplified refs
  const flForm = document.getElementById("firstlogin-form");
  const flUsername = document.getElementById("fl-username"); // hidden storage for username
  const flNewPw = document.getElementById("fl-new-password");
  const flConfirmPw = document.getElementById("fl-confirm-password");
  const flStrength = document.getElementById("fl-strength");
  const flConfirmMsg = document.getElementById("fl-confirm-msg");
  const flCreateBtn = document.getElementById("fl-create-btn");
  const flStep2Msg = document.getElementById("fl-step2-msg");

  // Robot & visuals
  const robot = document.getElementById("robot");
  const robotHead = document.getElementById("robot-head-group");
  const eyes = document.querySelectorAll(".eye");
  const pupils = document.querySelectorAll(".pupil");
  const miniRobot = document.getElementById("mini-robot");

  // Tabs
  const tabLogin = document.getElementById("tab-login");
  const tabFirst = document.getElementById("tab-firstlogin");

  // Theme toggle
  const themeToggle = document.getElementById("theme-toggle");
  const body = document.body;

  // helper functions
  function angle(cx, cy, ex, ey) {
    const dy = cy - ey;
    const dx = cx - ex;
    return (Math.atan2(dy, dx) * 180) / Math.PI;
  }
  function distance(x1, y1, x2, y2) {
    return Math.sqrt(Math.pow(x1 - x2, 2) + Math.pow(y1 - y2, 2));
  }

  // Keep animations & interactions intact (robot eye tracking)
  document.addEventListener("mousemove", (e) => {
    if (!robotHead) return;
    const rekt = robot.getBoundingClientRect();
    const robotHeadX = rekt.left + rekt.width * 0.5;
    const robotHeadY = rekt.top + rekt.height * 0.3;
    const mouseX = e.clientX;
    const mouseY = e.clientY;
    const angleDeg = angle(mouseX, mouseY, robotHeadX, robotHeadY);
    const maxDist = 14;
    const dist = Math.min(
      distance(mouseX, mouseY, robotHeadX, robotHeadY) / 25,
      maxDist
    );
    const x = Math.cos((angleDeg * Math.PI) / 180) * dist;
    const y = Math.sin((angleDeg * Math.PI) / 180) * dist;
    pupils.forEach((pupil) =>
      pupil.setAttribute("transform", `translate(${x}, ${y})`)
    );
    const headX = Math.max(
      Math.min((mouseX - window.innerWidth / 2) / 60, 15),
      -15
    );
    const headY = Math.max(
      Math.min((mouseY - window.innerHeight / 2) / 60, 10),
      -10
    );
    robotHead.setAttribute("transform", `translate(${headX}, ${headY})`);
  });

  function blink() {
    if (
      robot.classList.contains("robot-error") ||
      robot.classList.contains("robot-success")
    )
      return;
    eyes.forEach((eye) => eye.classList.add("blink"));
    setTimeout(() => eyes.forEach((eye) => eye.classList.remove("blink")), 150);
    setTimeout(blink, Math.random() * 4000 + 2000);
  }
  setTimeout(blink, 3000);

  // mouse spotlight / card tilt
  const loginCard = document.querySelector(".login-card");
  document.addEventListener("mousemove", (e) => {
    const x = e.clientX;
    const y = e.clientY;
    document.body.style.setProperty("--mouse-x", `${x}px`);
    document.body.style.setProperty("--mouse-y", `${y}px`);
    if (loginCard) {
      const rect = loginCard.getBoundingClientRect();
      const cardX = rect.left + rect.width / 2;
      const cardY = rect.top + rect.height / 2;
      const angleX = (y - cardY) / 25;
      const angleY = (cardX - x) / 25;
      loginCard.style.transform = `rotateX(${angleX}deg) rotateY(${angleY}deg)`;
      loginCard.style.setProperty("--border-x", `${x - rect.left}px`);
      loginCard.style.setProperty("--border-y", `${y - rect.top}px`);
    }
  });
  document.addEventListener("mouseleave", () => {
    if (loginCard) loginCard.style.transform = "rotateX(0) rotateY(0)";
  });

  // mini robot bounce on valid email
  const emailRegex = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
  emailInput.addEventListener("input", (e) => {
    if (miniRobot && emailRegex.test(e.target.value)) {
      if (!miniRobot.classList.contains("bounce")) {
        miniRobot.classList.add("bounce");
        setTimeout(() => miniRobot.classList.remove("bounce"), 1000);
      }
    }
  });

  // theme toggle
  if (localStorage.getItem("theme") === "light")
    body.classList.add("light-mode");
  themeToggle.addEventListener("click", () => {
    body.classList.toggle("light-mode");
    robot.classList.add("celebrate");
    setTimeout(() => robot.classList.remove("celebrate"), 800);
    localStorage.setItem(
      "theme",
      body.classList.contains("light-mode") ? "light" : "dark"
    );
  });

  // mini robot peek on email focus
  const miniEyes = document.querySelectorAll(".mini-eye");
  const emailWrapper = document.getElementById("email-wrapper");
  emailInput.addEventListener("focus", () =>
    emailWrapper.classList.add("peek")
  );
  emailInput.addEventListener("blur", () =>
    emailWrapper.classList.remove("peek")
  );

  // typing animations preserved
  [emailInput, passwordInput].forEach((input) => {
    input.addEventListener("input", (e) => {
      robot.classList.add("robot-typing");
      clearTimeout(input.typingTimeout);
      input.typingTimeout = setTimeout(
        () => robot.classList.remove("robot-typing"),
        500
      );
      if (input === emailInput) {
        const length = e.target.value.length;
        const progress = Math.min(length, 30) / 30;
        const currentOffset = -6 + (progress * 12);
        miniEyes.forEach((eye) => {
          const baseCx = eye.classList.contains("left") ? 35 : 65;
          eye.setAttribute("cx", baseCx + currentOffset);
        });
      }
    });
  });
  passwordInput.addEventListener("focus", () =>
    robot.classList.add("robot-smile")
  );
  passwordInput.addEventListener("blur", () =>
    robot.classList.remove("robot-smile")
  );

  // password toggle for login
  const toggleBtn = document.getElementById("toggle-password");
  const eyeIcon = document.querySelector(".eye-icon");
  const eyeOffIcon = document.querySelector(".eye-off-icon");
  toggleBtn.addEventListener("click", () => {
    const type =
      passwordInput.getAttribute("type") === "password" ? "text" : "password";
    passwordInput.setAttribute("type", type);
    if (type === "text") {
      // Password is visible -> show eye-off icon
      eyeIcon.classList.add("hidden");
      eyeOffIcon.classList.remove("hidden");
    } else {
      // Password is hidden -> show eye icon
      eyeIcon.classList.remove("hidden");
      eyeOffIcon.classList.add("hidden");
    }
  });

  // password toggles in first-login form
  document.getElementById("toggle-fl-new").addEventListener("click", () => {
    const el = flNewPw;
    el.type = el.type === "password" ? "text" : "password";
  });
  document.getElementById("toggle-fl-confirm").addEventListener("click", () => {
    const el = flConfirmPw;
    el.type = el.type === "password" ? "text" : "password";
  });

  // TAB SWITCHING: login tab is visible by default; first-login tab hidden until first-login
  tabLogin.addEventListener("click", () => {
    tabLogin.classList.add("active");
    tabFirst.classList.remove("active");
    document.getElementById("login-form").classList.add("active-tab");
    document.getElementById("login-form").classList.remove("hidden-tab");
    document.getElementById("firstlogin-form").classList.remove("active-tab");
    document.getElementById("firstlogin-form").classList.add("hidden-tab");
  });

  tabFirst.addEventListener("click", () => {
    tabFirst.classList.add("active");
    tabLogin.classList.remove("active");
    document.getElementById("firstlogin-form").classList.add("active-tab");
    document.getElementById("firstlogin-form").classList.remove("hidden-tab");
    document.getElementById("login-form").classList.remove("active-tab");
    document.getElementById("login-form").classList.add("hidden-tab");
  });

  // Adjust card height helper to reduce "card blown up" issue
  function adjustCardHeight() {
    const card = document.querySelector(".login-card");
    if (!card) return;
    card.style.height = "auto";
    // small delay so layout settled
    setTimeout(() => {
      card.style.height = card.scrollHeight + "px";
    }, 50);
  }

  // ---------- Sign-in launch animation helpers ----------
  const loaderOverlay = document.getElementById("oa-login-loader-overlay");
  const launchStatus = document.getElementById("oa-launch-status");

  const showLoadingVideo = () => {
    if (!loaderOverlay) return;
    loaderOverlay.classList.remove("is-success");
    if (launchStatus) launchStatus.textContent = "Signing you in…";
    // Restart CSS keyframe animations cleanly on repeat attempts
    loaderOverlay.classList.remove("is-visible");
    void loaderOverlay.offsetWidth;
    loaderOverlay.setAttribute("aria-hidden", "false");
    loaderOverlay.classList.add("is-visible");
  };

  const markLoadingSuccess = () => {
    if (!loaderOverlay) return;
    loaderOverlay.classList.add("is-success");
    if (launchStatus) launchStatus.textContent = "Welcome back!";
  };

  const hideLoadingVideo = () => {
    if (!loaderOverlay) return;
    loaderOverlay.classList.remove("is-visible", "is-success");
    loaderOverlay.setAttribute("aria-hidden", "true");
  };

  // ---------- LOGIN logic ----------
  form.addEventListener("submit", async (e) => {
    e.preventDefault();

    // Prevent double submission
    if (isSubmitting) {
      console.log("[LOGIN] Ignoring duplicate submit - already in progress");
      return;
    }
    isSubmitting = true;

    err.style.display = "none";
    const email = emailInput.value.trim();
    const password = passwordInput.value;

    if (!email || !password) {
      err.textContent = "Email and password are required";
      err.style.display = "block";
      handleError();
      isSubmitting = false;
      return;
    }

    loginBtn.disabled = true;
    btnText.classList.add("hidden");
    loader.classList.remove("hidden");
    showLoadingVideo();

    try {
      const base = API_BASE_URL.replace(/\/$/, '');
      const res = await fetch(`${base}/api/login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: email, password }),
      });
      const data = await res.json();

      // ===== FIRST LOGIN CASE =====
      // Backend returns { status: "first_login" } when stored hash is default.
      if (data && data.status === "first_login") {
        hideLoadingVideo();
        // Hide Login form and show First Login simplified form
        document.getElementById("login-form").classList.add("hidden-tab");

        // Show/enable the First Login tab and switch to it
        tabFirst.style.display = ""; // make tab visible
        tabFirst.click();

        // The one-time pass that proves the temporary password was typed just now (10 minutes, works once)
        firstLoginPass = data.reset_token || "";

        // Store username and enable new password inputs
        flUsername.value = email;
        flNewPw.disabled = false;
        flConfirmPw.disabled = false;
        flCreateBtn.disabled = true; // will enable when strength+match ok
        flStep2Msg.textContent =
          "Please create a new password for your account.";
        flStep2Msg.style.color = "#059669";

        // reduce card size if it expanded
        adjustCardHeight();

        // reset login UI visuals
        loginBtn.disabled = false;
        btnText.classList.remove("hidden");
        loader.classList.add("hidden");
        isSubmitting = false;

        return;
      }

      // ===== ACCOUNT LOCKED =====
      if (data && data.status === "locked") {
        hideLoadingVideo();
        loginBtn.disabled = false;
        btnText.classList.remove("hidden");
        loader.classList.add("hidden");
        isSubmitting = false;
        err.textContent = data.message || "Your account is locked. Contact HR or your admin to get your account back.";
        err.style.display = "block";
        handleError();
        return;
      }

      // ===== NORMAL ERROR (including 401) =====
      if (!res.ok) {
        hideLoadingVideo();
        loginBtn.disabled = false;
        btnText.classList.remove("hidden");
        loader.classList.add("hidden");
        isSubmitting = false;

        // Handle 401 with proper error message
        if (res.status === 401) {
          // after the second wrong try the server says how many are left
          err.textContent = (data && (data.message || data.error)) || "Invalid credentials. Please try again.";
        } else {
          err.textContent = (data && data.message) || (data && data.error) || "Login failed";
        }
        err.style.display = "block";
        handleError();
        return;
      }

      // ===== SUCCESS =====
      markLoadingSuccess();
      handleSuccess();
      
      const isDemoSession = !!(data.is_demo || (data.user && data.user.is_demo));

      // Request push notification permission upon successful user gesture (skip inside public demo iframe)
      if (!isDemoSession) {
        try {
          requestNotificationPermission().then(permission => {
              console.log('[LOGIN] Notification permission status:', permission);
          });
        } catch (e) {
            console.warn('[LOGIN] Failed to request notification permission:', e);
        }
      }

      const u = data.user || {};
      const displayName = u.name || u.full_name || u.username || email;
      const empId = u.employee_id || u.id || u.emp_id || u.email || email;
      const { role, isAdmin, isManager } = deriveRoleInfo({
        ...u,
        designation: u.designation,
      });
      state.user = {
        name: displayName,
        initials:
          String(displayName)
            .split(" ")
            .map((x) => x[0])
            .join("")
            .slice(0, 2)
            .toUpperCase() || "US",
        id: empId,
        email,
        designation: u.designation || "",
        role,
        access_level: role,
        is_admin: isAdmin,
        is_manager: isManager,
        ...(isDemoSession ? { is_demo: true } : {}),
      };
      // ===== FACE VERIFICATION CHECK (MUST BE FIRST) =====
      // If face verification is required, redirect to FaceAuth BEFORE storing auth
      // This prevents users from bypassing face verification by navigating to dashboard
      if (data.face_verification_required && data.face_verify_url) {
        // DEBUG: Log the exact URL we're redirecting to
        console.log("[FACEAUTH] Redirecting to external-verify:", data.face_verify_url);

        // Store only the token and pending user data for FaceAuth flow
        try {
          localStorage.setItem("face_auth_token", data.token);
          localStorage.setItem("face_verified", "false");
          localStorage.setItem("pending_user", JSON.stringify(state.user));
          // Do NOT set "auth" - user is not fully authenticated yet
        } catch {}

        setTimeout(() => {
          const appContent = document.getElementById("app-content");
          if (appContent) appContent.classList.add("page-exit-anim");
          setTimeout(() => {
            // Redirect to FaceAuth /external-verify endpoint
            console.log("[FACEAUTH] Now navigating to:", data.face_verify_url);
            window.location.href = data.face_verify_url;
          }, 900);
        }, 1000);
        return;
      }

      // ===== FACE VERIFIED - PROCEED WITH FULL AUTH =====
      state.authenticated = true;

      // Store face auth token if provided
      if (data.token) {
        try {
          localStorage.setItem("face_auth_token", data.token);
          localStorage.setItem("face_verified", data.face_verified ? "true" : "false");
        } catch {}
      }

      try {
        persistAuthState(
          { authenticated: true, user: state.user },
          role,
          { authToken: data.token, faceVerified: data.face_verified }
        );
        localStorage.setItem("role", role);
        localStorage.setItem("auth_version", "2026-02-27-identity-fix");
        // Store login date for midnight force-logout guard (IST)
        const _istOff = 5.5 * 60 * 60 * 1000;
        localStorage.setItem("login_date", new Date(Date.now() + (new Date().getTimezoneOffset() * 60000) + _istOff).toISOString().slice(0, 10));
        localStorage.setItem("auth_session_started_at", new Date().toISOString());
      } catch {}

      try {
        const all = await listEmployees(1, 5000);
        const match = (all.items || []).find(
          (e) => (e.email || "").toLowerCase() === email.toLowerCase()
        );
        if (match && match.employee_id) {
          state.user.id = match.employee_id;
          try {
            persistAuthState(
              { authenticated: true, user: state.user },
              role,
              { authToken: data.token, faceVerified: data.face_verified }
            );
          } catch {}
        }
      } catch {}

      startNotificationPolling();

      // Normal flow - go to dashboard
      setTimeout(() => {
        const appContent = document.getElementById("app-content");
        if (appContent) appContent.classList.add("page-exit-anim");
        setTimeout(() => {
          window.location.href = "/index.html#/";
        }, 900);
      }, 1000);
    } catch (ex) {
      hideLoadingVideo();
      loginBtn.disabled = false;
      btnText.classList.remove("hidden");
      loader.classList.add("hidden");
      isSubmitting = false;
      err.textContent = ex.message || "Unexpected error";
      err.style.display = "block";
      handleError();
    }
  });

  // ---------- FIRST LOGIN: new password actions ----------
  function checkFlStrength() {
    const pw = flNewPw.value || "";
    const rules = [
      pw.length >= 8,
      /[A-Z]/.test(pw),
      /\d/.test(pw),
      /[@$!%*?&#]/.test(pw),
    ];
    if (rules.every(Boolean)) {
      flStrength.textContent = "Strong password ✔";
      flStrength.style.color = "#059669";
      return true;
    } else {
      flStrength.textContent =
        "Password must be ≥8 chars, include uppercase, number and special char";
      flStrength.style.color = "#ef4444";
      return false;
    }
  }

  function checkFlMatch() {
    const a = flNewPw.value || "";
    const b = flConfirmPw.value || "";
    if (!b) {
      flConfirmMsg.textContent = "";
      return false;
    }
    if (a === b) {
      flConfirmMsg.textContent = "Passwords match ✔";
      flConfirmMsg.style.color = "#059669";
      return true;
    } else {
      flConfirmMsg.textContent = "Passwords do not match";
      flConfirmMsg.style.color = "#ef4444";
      return false;
    }
  }

  flNewPw.addEventListener("input", () => {
    const good = checkFlStrength();
    const match = checkFlMatch();
    flCreateBtn.disabled = !(good && match);
  });

  flConfirmPw.addEventListener("input", () => {
    const match = checkFlMatch();
    const good = checkFlStrength();
    flCreateBtn.disabled = !(good && match);
  });

  // Create new password -> call reset-password with the one-time pass from the first sign-in
  flCreateBtn.addEventListener("click", async () => {
    flStep2Msg.textContent = "";
    flCreateBtn.disabled = true;
    flCreateBtn.textContent = "Updating...";

    const username = (flUsername.value || "").trim();
    const new_password = flNewPw.value || "";

    if (!username || !new_password) {
      flStep2Msg.style.color = "#ef4444";
      flStep2Msg.textContent = "Missing fields";
      flCreateBtn.disabled = false;
      flCreateBtn.textContent = "Create New Password";
      return;
    }

    try {
      const base = API_BASE_URL.replace(/\/$/, '');
      const res = await fetch(`${base}/api/reset-password`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ token: firstLoginPass, new_password }),
      });
      const data = await res.json();

      if (res.ok && data.status === "success") {
        flStep2Msg.style.color = "#059669";
        flStep2Msg.textContent =
          "Password created successfully. Returning to login...";

        firstLoginPass = "";

        // Hide first-login UI, show login tab and prefill email
        tabFirst.style.display = "none"; // hide first-login tab again if you want only login visible initially
        tabLogin.click();
        emailInput.value = username;
        passwordInput.value = "";

        // reset fields & state
        flNewPw.value = "";
        flConfirmPw.value = "";
        flNewPw.disabled = true;
        flConfirmPw.disabled = true;
        flCreateBtn.disabled = true;
        flUsername.value = "";

        adjustCardHeight();
      } else {
        flStep2Msg.style.color = "#ef4444";
        flStep2Msg.textContent =
          (data && data.message) || "Failed to update password";
      }
    } catch (ex) {
      flStep2Msg.style.color = "#ef4444";
      flStep2Msg.textContent = ex.message || "Unexpected error";
    } finally {
      flCreateBtn.disabled = false;
      flCreateBtn.textContent = "Create New Password";
    }
  });

  // ---------- small animation helpers ----------
  function handleError() {
    robot.classList.remove("robot-success");
    robot.classList.add("robot-error");
    robot.classList.add("shake");
    setTimeout(() => robot.classList.remove("shake"), 500);
    setTimeout(() => robot.classList.remove("robot-error"), 2000);
  }

  function handleSuccess() {
    robot.classList.remove("robot-error");
    robot.classList.add("robot-success");
    btnText.textContent = "Access Granted";
    btnText.classList.remove("hidden");
    loader.classList.add("hidden");
  }

  // allow external toggling if needed by other modules
  window.__markFirstLoginSimplified = (username) => {
    // This exposes a helper to programmatically open first-login simplified flow
    tabFirst.style.display = "";
    tabFirst.click();
    flUsername.value = username || "";
    flNewPw.disabled = false;
    flConfirmPw.disabled = false;
    flCreateBtn.disabled = true;
    adjustCardHeight();
  };

  // final adjust on load
  setTimeout(adjustCardHeight, 120);
};
