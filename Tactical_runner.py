from OpenGL.GL import *
from OpenGL.GLU import *
from OpenGL.GLUT import *
import math
import random

# ---------------------------
# Core configuration
# ---------------------------
WINDOW_W = 1180
WINDOW_H = 760
FOV_Y = 72.0

LANE_WIDTH = 42.0
LANE_CENTERS = (-LANE_WIDTH, 0.0, LANE_WIDTH)
TRACK_HALF_WIDTH = 84.0
TRACK_VIEW_AHEAD = 520.0
TRACK_VIEW_BEHIND = 80.0

PLAYER_MAX_HEALTH = 100
PLAYER_MAX_LIVES = 3
PLAYER_COLLISION_RADIUS = 10.0
PLAYER_COLLISION_FRONT = 12.0
PLAYER_LANE_SWITCH_SPEED = 240.0

BASE_FORWARD_SPEED = 72.0
MAX_ADDITIONAL_SPEED = 110.0

BULLET_SPEED = 320.0
BULLET_DAMAGE = 1.5
BULLET_RADIUS = 3.4
BULLET_COOLDOWN = 0.17
BULLET_TTL = 3.2

RPG_SPEED = 225.0
RPG_BLAST_RADIUS = 26.0
RPG_COOLDOWN = 0.8
RPG_TTL = 2.5

FOCUS_MAX = 100.0
FOCUS_GAIN_NEAR_MISS = 16.0
FOCUS_ACTIVATION_COST = 35.0
FOCUS_SLOW_FACTOR = 0.45

SPAWN_LOOKAHEAD = 420.0
SPAWN_START_OFFSET = 180.0
BASE_ROW_GAP = 74.0

POWERUP_LOOKAHEAD = 380.0
POWERUP_BASE_GAP_MIN = 230.0
POWERUP_BASE_GAP_MAX = 330.0

DESPAWN_DISTANCE_BEHIND = 68.0
NEAR_MISS_MAX_LATERAL = 49.0

CAMERA_FOLLOW_RATE = 8.0

OBSTACLE_TYPES = {
    "weak": {
        "health": 1,
        "radius": 11.0,
        "height": 16.0,
        "damage": 22,
        "score": 16,
        "color": (0.20, 0.90, 0.32),
    },
    "normal": {
        "health": 2,
        "radius": 13.0,
        "height": 20.0,
        "damage": 34,
        "score": 26,
        "color": (0.95, 0.58, 0.16),
    },
    "heavy": {
        "health": 4,
        "radius": 16.0,
        "height": 27.0,
        "damage": 56,
        "score": 44,
        "color": (0.84, 0.18, 0.20),
    },
}

# ---------------------------
# Runtime state
# ---------------------------
player_lane = 1
player_x = 0.0
player_z = 0.0
player_health = PLAYER_MAX_HEALTH
player_lives = PLAYER_MAX_LIVES
invulnerable_time = 0.0

forward_speed = BASE_FORWARD_SPEED
difficulty = 1.0

score = 0
distance_run = 0.0

focus_meter = 0.0
focus_active = False
focus_timer = 0.0

rpg_ammo = 0

paused = False
game_over = False

next_row_z = SPAWN_START_OFFSET
next_powerup_z = 260.0
row_counter = 0

obstacles = []
bullets = []
rpg_projectiles = []
powerups = []

last_bullet_time = -999.0
last_rpg_time = -999.0

elapsed_play_time = 0.0
last_frame_time = 0.0

camera_x = 0.0
camera_y = 62.0
camera_z = -120.0


# ---------------------------
# Utility and game logic
# ---------------------------
def clamp(v, lo, hi):
    return max(lo, min(hi, v))


def lerp(a, b, t):
    return a + (b - a) * t


def current_time_sec():
    return glutGet(GLUT_ELAPSED_TIME) * 0.001


def lane_target_x():
    return LANE_CENTERS[player_lane]


def obstacle_type_for_difficulty():
    weak_w = clamp(0.44 - 0.045 * difficulty, 0.10, 0.45)
    heavy_w = clamp(0.08 + 0.045 * difficulty, 0.06, 0.58)
    normal_w = max(0.05, 1.0 - weak_w - heavy_w)

    r = random.random()
    if r < weak_w:
        return "weak"
    if r < weak_w + normal_w:
        return "normal"
    return "heavy"


def obstacle_from_type(lane, z_pos, kind, row_id):
    cfg = OBSTACLE_TYPES[kind]
    return {
        "lane": lane,
        "x": LANE_CENTERS[lane],
        "z": z_pos,
        "type": kind,
        "health": cfg["health"],
        "max_health": cfg["health"],
        "radius": cfg["radius"],
        "height": cfg["height"],
        "damage": cfg["damage"],
        "score": cfg["score"],
        "color": cfg["color"],
        "row_id": row_id,
        "near_miss_awarded": False,
    }


def estimate_shots_before_collision(row_z):
    distance = max(0.0, row_z - player_z - 12.0)
    est_speed = max(BASE_FORWARD_SPEED, forward_speed)
    t = distance / est_speed
    return max(0, int(t / BULLET_COOLDOWN) + 1)


def ensure_survivable_row(row_obs, row_z):
    lane_map = {obs["lane"]: obs for obs in row_obs}
    shots = estimate_shots_before_collision(row_z)

    for lane in range(3):
        obs = lane_map.get(lane)
        if obs is None:
            return row_obs
        if obs["health"] <= shots:
            return row_obs

    easiest = min(row_obs, key=lambda o: o["health"])
    if shots <= 0:
        row_obs.remove(easiest)
        return row_obs

    weak_cfg = OBSTACLE_TYPES["weak"]
    easiest["type"] = "weak"
    easiest["health"] = max(1, min(2, shots))
    easiest["max_health"] = easiest["health"]
    easiest["radius"] = weak_cfg["radius"]
    easiest["height"] = weak_cfg["height"]
    easiest["damage"] = weak_cfg["damage"]
    easiest["score"] = weak_cfg["score"]
    easiest["color"] = weak_cfg["color"]
    return row_obs


def spawn_row(z_spawn):
    global row_counter, obstacles

    row_counter += 1
    row_id = row_counter

    occ_prob = clamp(0.34 + 0.04 * difficulty, 0.34, 0.74)
    row_obs = []

    for lane in range(3):
        if random.random() < occ_prob:
            kind = obstacle_type_for_difficulty()
            row_obs.append(obstacle_from_type(lane, z_spawn + random.uniform(-2.5, 2.5), kind, row_id))

    if not row_obs:
        lane = random.randint(0, 2)
        row_obs.append(obstacle_from_type(lane, z_spawn, "weak", row_id))

    row_obs = ensure_survivable_row(row_obs, z_spawn)
    if not row_obs:
        lane = random.randint(0, 2)
        row_obs = [obstacle_from_type(lane, z_spawn, "weak", row_id)]

    obstacles.extend(row_obs)


def maybe_spawn_obstacles():
    global next_row_z
    while next_row_z < player_z + SPAWN_LOOKAHEAD:
        spawn_row(next_row_z)
        gap = BASE_ROW_GAP - min(20.0, difficulty * 2.8) + random.uniform(-4.0, 10.0)
        next_row_z += max(25.0, gap)


def spawn_powerup(z_spawn):
    lane = random.randint(0, 2)
    powerups.append({
        "kind": "rpg",
        "x": LANE_CENTERS[lane],
        "z": z_spawn,
        "spin": random.uniform(0.0, 360.0),
    })


def maybe_spawn_powerups():
    global next_powerup_z
    while next_powerup_z < player_z + POWERUP_LOOKAHEAD:
        if random.random() < 0.70:
            spawn_powerup(next_powerup_z)
        gap_lo = POWERUP_BASE_GAP_MIN - min(70.0, difficulty * 7.0)
        gap_hi = POWERUP_BASE_GAP_MAX - min(85.0, difficulty * 7.5)
        next_powerup_z += random.uniform(max(150.0, gap_lo), max(200.0, gap_hi))


def add_focus(value):
    global focus_meter
    focus_meter = clamp(focus_meter + value, 0.0, FOCUS_MAX)


def activate_focus():
    global focus_active, focus_timer, focus_meter
    if game_over or focus_active:
        return
    if focus_meter < FOCUS_ACTIVATION_COST:
        return

    focus_meter -= FOCUS_ACTIVATION_COST
    focus_active = True
    focus_timer = 2.2 + clamp(focus_meter / 24.0, 0.0, 2.2)


def shift_lane(direction):
    global player_lane
    if game_over:
        return
    player_lane = int(clamp(player_lane + direction, 0, 2))


def fire_bullet():
    global last_bullet_time
    if game_over:
        return

    now = current_time_sec()
    if now - last_bullet_time < BULLET_COOLDOWN:
        return

    last_bullet_time = now
    bullets.append({
        "x": player_x,
        "z": player_z + 10.0,
        "vx": 0.0,
        "vz": BULLET_SPEED + forward_speed * 0.45,
        "radius": BULLET_RADIUS,
        "ttl": BULLET_TTL,
    })


def fire_rpg():
    global last_rpg_time, rpg_ammo
    if game_over or rpg_ammo <= 0:
        return

    now = current_time_sec()
    if now - last_rpg_time < RPG_COOLDOWN:
        return

    last_rpg_time = now
    rpg_ammo -= 1
    rpg_projectiles.append({
        "x": player_x,
        "z": player_z + 12.0,
        "vz": RPG_SPEED + forward_speed * 0.50,
        "ttl": RPG_TTL,
    })


def destroy_obstacle(obs, bonus=0):
    global score
    score += obs["score"] + bonus
    if obs in obstacles:
        obstacles.remove(obs)


def explode_rpg(x, z):
    victims = []
    for obs in obstacles:
        dx = obs["x"] - x
        dz = obs["z"] - z
        extra = obs["radius"] * 0.75
        if dx * dx + dz * dz <= (RPG_BLAST_RADIUS + extra) ** 2:
            victims.append(obs)

    for obs in victims:
        destroy_obstacle(obs, bonus=10)


def apply_player_damage(damage):
    global player_health, player_lives, game_over, invulnerable_time
    global player_lane, player_x, focus_active, focus_timer, focus_meter, obstacles

    if invulnerable_time > 0.0 or game_over:
        return

    player_health -= damage
    invulnerable_time = 0.52

    if player_health > 0:
        return

    player_lives -= 1
    if player_lives <= 0:
        player_health = 0
        game_over = True
        return

    player_health = PLAYER_MAX_HEALTH
    player_lane = 1
    player_x = lane_target_x()
    invulnerable_time = 1.1
    focus_active = False
    focus_timer = 0.0
    focus_meter = max(0.0, focus_meter - 18.0)

    safe_obstacles = []
    for obs in obstacles:
        if abs(obs["z"] - player_z) < 45.0 and abs(obs["x"] - player_x) < 30.0:
            continue
        safe_obstacles.append(obs)
    obstacles = safe_obstacles


def update_difficulty(dt):
    global difficulty, forward_speed
    difficulty = 1.0 + elapsed_play_time / 30.0 + score / 430.0
    target_speed = BASE_FORWARD_SPEED + min(MAX_ADDITIONAL_SPEED, elapsed_play_time * 1.1 + score * 0.035)
    forward_speed = lerp(forward_speed, target_speed, clamp(dt * 2.6, 0.0, 1.0))


def update_camera(dt):
    global camera_x, camera_y, camera_z

    desired_x = player_x * 0.72
    desired_y = 52.0 + min(32.0, forward_speed * 0.18)
    desired_z = player_z - (128.0 + min(72.0, forward_speed * 0.80))

    alpha = 1.0 - math.exp(-CAMERA_FOLLOW_RATE * max(0.0, dt))
    camera_x = lerp(camera_x, desired_x, alpha)
    camera_y = lerp(camera_y, desired_y, alpha)
    camera_z = lerp(camera_z, desired_z, alpha)


def update_player(dt):
    global player_x
    target_x = lane_target_x()
    delta = target_x - player_x
    max_step = PLAYER_LANE_SWITCH_SPEED * dt
    player_x += clamp(delta, -max_step, max_step)


def update_bullets(dt):
    alive = []
    for b in bullets:
        b["x"] += b["vx"] * dt
        b["z"] += b["vz"] * dt
        b["ttl"] -= dt

        if b["ttl"] <= 0.0:
            continue
        if b["z"] < player_z - 20.0 or b["z"] > player_z + TRACK_VIEW_AHEAD + 140.0:
            continue
        if abs(b["x"]) > TRACK_HALF_WIDTH + 25.0:
            continue

        hit = None
        for obs in obstacles:
            if abs(obs["z"] - b["z"]) > 22.0:
                continue
            dx = obs["x"] - b["x"]
            dz = obs["z"] - b["z"]
            if dx * dx + dz * dz <= (obs["radius"] + b["radius"]) ** 2:
                hit = obs
                break

        if hit is not None:
            hit["health"] -= BULLET_DAMAGE
            if hit["health"] <= 0:
                destroy_obstacle(hit)
            continue

        alive.append(b)

    bullets[:] = alive


def update_rpg_projectiles(dt):
    alive = []
    for rocket in rpg_projectiles:
        rocket["z"] += rocket["vz"] * dt
        rocket["ttl"] -= dt
        exploded = False

        for obs in obstacles:
            if abs(obs["z"] - rocket["z"]) > 20.0:
                continue
            if abs(obs["x"] - rocket["x"]) <= RPG_BLAST_RADIUS:
                explode_rpg(rocket["x"], rocket["z"])
                exploded = True
                break

        if exploded:
            continue

        if rocket["ttl"] <= 0.0:
            explode_rpg(rocket["x"], rocket["z"])
            continue

        if rocket["z"] > player_z + TRACK_VIEW_AHEAD + 160.0:
            continue

        alive.append(rocket)

    rpg_projectiles[:] = alive


def update_obstacles_and_collisions():
    keep = []
    for obs in obstacles:
        if obs["z"] < player_z - DESPAWN_DISTANCE_BEHIND:
            if not obs["near_miss_awarded"]:
                lateral = abs(obs["x"] - player_x)
                collision_band = PLAYER_COLLISION_RADIUS + obs["radius"]
                if collision_band < lateral <= NEAR_MISS_MAX_LATERAL:
                    add_focus(FOCUS_GAIN_NEAR_MISS)
                obs["near_miss_awarded"] = True
            continue

        dz = abs(obs["z"] - (player_z + 4.0))
        dx = abs(obs["x"] - player_x)
        if dz <= PLAYER_COLLISION_FRONT and dx <= PLAYER_COLLISION_RADIUS + obs["radius"]:
            apply_player_damage(obs["damage"])
            continue

        keep.append(obs)

    obstacles[:] = keep


def update_powerups(dt):
    global rpg_ammo, score
    keep = []

    for p in powerups:
        p["spin"] = (p["spin"] + 120.0 * dt) % 360.0
        if p["z"] < player_z - DESPAWN_DISTANCE_BEHIND:
            continue

        dz = abs(p["z"] - player_z)
        dx = abs(p["x"] - player_x)
        if dz <= 12.0 and dx <= 13.0:
            if p["kind"] == "rpg":
                rpg_ammo += 1
                score += 12
            continue

        keep.append(p)

    powerups[:] = keep


def update_game(dt):
    global elapsed_play_time, player_z, distance_run, invulnerable_time
    global focus_active, focus_timer

    if paused or game_over:
        update_camera(dt)
        return

    elapsed_play_time += dt

    if invulnerable_time > 0.0:
        invulnerable_time = max(0.0, invulnerable_time - dt)

    if focus_active:
        focus_timer -= dt
        if focus_timer <= 0.0:
            focus_active = False
            focus_timer = 0.0

    update_difficulty(dt)
    update_player(dt)

    sim_factor = FOCUS_SLOW_FACTOR if focus_active else 1.0
    dz = forward_speed * sim_factor * dt
    player_z += dz
    distance_run = player_z * 0.1

    maybe_spawn_obstacles()
    maybe_spawn_powerups()
    update_bullets(dt)
    update_rpg_projectiles(dt)
    update_obstacles_and_collisions()
    update_powerups(dt)
    update_camera(dt)


def reset_game():
    global player_lane, player_x, player_z, player_health, player_lives, invulnerable_time
    global forward_speed, difficulty, score, distance_run, focus_meter, focus_active, focus_timer
    global rpg_ammo, paused, game_over, next_row_z, next_powerup_z, row_counter
    global obstacles, bullets, rpg_projectiles, powerups
    global last_bullet_time, last_rpg_time, elapsed_play_time, last_frame_time
    global camera_x, camera_y, camera_z

    player_lane = 1
    player_x = 0.0
    player_z = 0.0
    player_health = PLAYER_MAX_HEALTH
    player_lives = PLAYER_MAX_LIVES
    invulnerable_time = 0.0

    forward_speed = BASE_FORWARD_SPEED
    difficulty = 1.0
    score = 0
    distance_run = 0.0

    focus_meter = 0.0
    focus_active = False
    focus_timer = 0.0

    rpg_ammo = 0
    paused = False
    game_over = False

    next_row_z = SPAWN_START_OFFSET
    next_powerup_z = 260.0
    row_counter = 0

    obstacles = []
    bullets = []
    rpg_projectiles = []
    powerups = []

    last_bullet_time = -999.0
    last_rpg_time = -999.0
    elapsed_play_time = 0.0
    last_frame_time = current_time_sec()

    camera_x = 0.0
    camera_y = 62.0
    camera_z = -125.0


# ---------------------------
# Rendering helpers
# ---------------------------
def draw_text(x, y, text, font=GLUT_BITMAP_HELVETICA_18):
    glColor3f(1.0, 1.0, 1.0)
    glMatrixMode(GL_PROJECTION)
    glPushMatrix()
    glLoadIdentity()
    gluOrtho2D(0, WINDOW_W, 0, WINDOW_H)

    glMatrixMode(GL_MODELVIEW)
    glPushMatrix()
    glLoadIdentity()

    glRasterPos2f(x, y)
    for ch in text:
        glutBitmapCharacter(font, ord(ch))

    glPopMatrix()
    glMatrixMode(GL_PROJECTION)
    glPopMatrix()
    glMatrixMode(GL_MODELVIEW)


def draw_scaled_cube(sx, sy, sz):
    glPushMatrix()
    glScalef(sx, sy, sz)
    glutSolidCube(1.0)
    glPopMatrix()


def draw_sphere(radius, slices=14, stacks=14):
    gluSphere(gluNewQuadric(), radius, slices, stacks)


def draw_track():
    start_z = int((player_z - TRACK_VIEW_BEHIND) // 24.0) * 24
    end_z = player_z + TRACK_VIEW_AHEAD

    z = start_z
    tile = 0
    while z < end_z:
        z2 = z + 24.0
        if tile % 2 == 0:
            glColor3f(0.10, 0.11, 0.13)
        else:
            glColor3f(0.12, 0.13, 0.15)

        glBegin(GL_QUADS)
        glVertex3f(-TRACK_HALF_WIDTH, 0.0, z)
        glVertex3f(TRACK_HALF_WIDTH, 0.0, z)
        glVertex3f(TRACK_HALF_WIDTH, 0.0, z2)
        glVertex3f(-TRACK_HALF_WIDTH, 0.0, z2)
        glEnd()

        z = z2
        tile += 1

    for lane_x in (-LANE_WIDTH * 0.5, LANE_WIDTH * 0.5):
        glColor3f(0.82, 0.82, 0.88)
        glBegin(GL_QUADS)
        glVertex3f(lane_x - 0.7, 0.03, start_z)
        glVertex3f(lane_x + 0.7, 0.03, start_z)
        glVertex3f(lane_x + 0.7, 0.03, end_z)
        glVertex3f(lane_x - 0.7, 0.03, end_z)
        glEnd()

    wall_h = 17.0
    glColor3f(0.22, 0.28, 0.36)
    glBegin(GL_QUADS)
    glVertex3f(-TRACK_HALF_WIDTH, 0.0, start_z)
    glVertex3f(-TRACK_HALF_WIDTH, wall_h, start_z)
    glVertex3f(-TRACK_HALF_WIDTH, wall_h, end_z)
    glVertex3f(-TRACK_HALF_WIDTH, 0.0, end_z)
    glEnd()

    glBegin(GL_QUADS)
    glVertex3f(TRACK_HALF_WIDTH, 0.0, start_z)
    glVertex3f(TRACK_HALF_WIDTH, wall_h, start_z)
    glVertex3f(TRACK_HALF_WIDTH, wall_h, end_z)
    glVertex3f(TRACK_HALF_WIDTH, 0.0, end_z)
    glEnd()


def draw_player():
    glPushMatrix()
    glTranslatef(player_x, 0.0, player_z)

    if invulnerable_time > 0.0:
        if int(current_time_sec() * 20.0) % 2 == 0:
            glColor3f(0.90, 0.90, 0.25)
        else:
            glColor3f(0.32, 0.77, 0.98)
    else:
        glColor3f(0.32, 0.77, 0.98)

    glPushMatrix()
    glTranslatef(0.0, 10.0, 0.0)
    draw_scaled_cube(12.0, 20.0, 8.0)
    glPopMatrix()

    glPushMatrix()
    glTranslatef(0.0, 24.0, 0.0)
    glColor3f(0.95, 0.84, 0.70)
    draw_sphere(4.8)
    glPopMatrix()

    glColor3f(0.15, 0.18, 0.86)
    glPushMatrix()
    glTranslatef(-3.0, 2.5, 0.0)
    glRotatef(-90.0, 1.0, 0.0, 0.0)
    gluCylinder(gluNewQuadric(), 1.6, 1.6, 7.0, 10, 10)
    glPopMatrix()

    glPushMatrix()
    glTranslatef(3.0, 2.5, 0.0)
    glRotatef(-90.0, 1.0, 0.0, 0.0)
    gluCylinder(gluNewQuadric(), 1.6, 1.6, 7.0, 10, 10)
    glPopMatrix()

    glColor3f(0.80, 0.80, 0.86)
    glPushMatrix()
    glTranslatef(0.0, 14.5, 4.0)
    glRotatef(-90.0, 1.0, 0.0, 0.0)
    gluCylinder(gluNewQuadric(), 1.1, 0.9, 8.0, 10, 10)
    glPopMatrix()

    glPopMatrix()


def draw_obstacle(obs):
    glPushMatrix()
    glTranslatef(obs["x"], 0.0, obs["z"])

    r, g, b = obs["color"]
    glColor3f(r, g, b)

    if obs["type"] == "weak":
        glTranslatef(0.0, obs["radius"], 0.0)
        draw_sphere(obs["radius"], 16, 16)

    elif obs["type"] == "normal":
        glPushMatrix()
        glTranslatef(0.0, obs["height"] * 0.46, 0.0)
        draw_scaled_cube(obs["radius"] * 1.25, obs["height"] * 0.90, obs["radius"] * 1.25)
        glPopMatrix()

        glPushMatrix()
        glTranslatef(0.0, obs["height"] * 1.06, 0.0)
        glColor3f(0.95, 0.77, 0.26)
        draw_sphere(obs["radius"] * 0.30, 12, 12)
        glPopMatrix()

    else:
        glPushMatrix()
        glTranslatef(0.0, obs["height"] * 0.52, 0.0)
        glRotatef(-90.0, 1.0, 0.0, 0.0)
        gluCylinder(gluNewQuadric(), obs["radius"] * 0.92, obs["radius"] * 0.92, obs["height"], 16, 8)
        glPopMatrix()

        glPushMatrix()
        glTranslatef(0.0, obs["height"] + 2.0, 0.0)
        glColor3f(0.95, 0.28, 0.30)
        draw_sphere(obs["radius"] * 0.42, 12, 12)
        glPopMatrix()

    ratio = obs["health"] / float(max(1, obs["max_health"]))
    y = obs["height"] + 8.0
    w = 14.0

    glColor3f(0.10, 0.10, 0.10)
    glBegin(GL_QUADS)
    glVertex3f(-w, y, 0.0)
    glVertex3f(w, y, 0.0)
    glVertex3f(w, y + 2.0, 0.0)
    glVertex3f(-w, y + 2.0, 0.0)
    glEnd()

    glColor3f(0.12, 0.90, 0.28)
    glBegin(GL_QUADS)
    glVertex3f(-w + 0.6, y + 0.2, 0.1)
    glVertex3f(-w + 0.6 + (2 * w - 1.2) * ratio, y + 0.2, 0.1)
    glVertex3f(-w + 0.6 + (2 * w - 1.2) * ratio, y + 1.8, 0.1)
    glVertex3f(-w + 0.6, y + 1.8, 0.1)
    glEnd()

    glPopMatrix()


def draw_bullet(b):
    glPushMatrix()
    glTranslatef(b["x"], 9.5, b["z"])
    glColor3f(1.0, 0.92, 0.24)
    draw_sphere(2.1, 10, 10)
    glPopMatrix()


def draw_rpg(rocket):
    glPushMatrix()
    glTranslatef(rocket["x"], 9.8, rocket["z"])
    glColor3f(1.0, 0.45, 0.15)
    glRotatef(-90.0, 1.0, 0.0, 0.0)
    gluCylinder(gluNewQuadric(), 2.1, 1.1, 8.0, 12, 10)
    glPopMatrix()


def draw_powerup(powerup):
    glPushMatrix()
    glTranslatef(powerup["x"], 8.0, powerup["z"])
    glRotatef(powerup["spin"], 0.0, 1.0, 0.0)

    glColor3f(0.92, 0.20, 0.95)
    glPushMatrix()
    glRotatef(-90.0, 1.0, 0.0, 0.0)
    gluCylinder(gluNewQuadric(), 2.4, 2.4, 1.0, 12, 8)
    glPopMatrix()

    glColor3f(0.98, 0.84, 0.20)
    glPushMatrix()
    glRotatef(-90.0, 1.0, 0.0, 0.0)
    gluCylinder(gluNewQuadric(), 1.0, 0.7, 5.5, 10, 10)
    glPopMatrix()

    glColor3f(0.98, 0.95, 0.28)
    glPushMatrix()
    glTranslatef(0.0, 0.0, 2.6)
    draw_sphere(0.9, 10, 10)
    glPopMatrix()

    glPopMatrix()


def draw_text_in_hud(x, y, text, font=GLUT_BITMAP_HELVETICA_18):
    glRasterPos2f(x, y)
    for ch in text:
        glutBitmapCharacter(font, ord(ch))


def draw_bar_2d(x, y, w, h, ratio, fg, bg):
    r = clamp(ratio, 0.0, 1.0)

    glColor3f(bg[0], bg[1], bg[2])
    glBegin(GL_QUADS)
    glVertex3f(x, y, 0.0)
    glVertex3f(x + w, y, 0.0)
    glVertex3f(x + w, y + h, 0.0)
    glVertex3f(x, y + h, 0.0)
    glEnd()

    glColor3f(fg[0], fg[1], fg[2])
    glBegin(GL_QUADS)
    glVertex3f(x + 1.0, y + 1.0, 0.1)
    glVertex3f(x + 1.0 + (w - 2.0) * r, y + 1.0, 0.1)
    glVertex3f(x + 1.0 + (w - 2.0) * r, y + h - 1.0, 0.1)
    glVertex3f(x + 1.0, y + h - 1.0, 0.1)
    glEnd()


def draw_hud():
    glMatrixMode(GL_PROJECTION)
    glPushMatrix()
    glLoadIdentity()
    gluOrtho2D(0, WINDOW_W, 0, WINDOW_H)

    glMatrixMode(GL_MODELVIEW)
    glPushMatrix()
    glLoadIdentity()

    glColor3f(0.95, 0.96, 0.98)
    draw_text_in_hud(18, WINDOW_H - 28, f"Score: {score}")
    draw_text_in_hud(18, WINDOW_H - 54, f"Lives: {player_lives}")
    draw_text_in_hud(18, WINDOW_H - 80, f"Speed: {forward_speed:.1f}")
    draw_text_in_hud(18, WINDOW_H - 106, f"RPG: {rpg_ammo}")
    draw_text_in_hud(18, WINDOW_H - 132, f"Distance: {int(distance_run)}m")

    draw_text_in_hud(18, 70, "Health")
    draw_bar_2d(18, 48, 230, 16, player_health / float(PLAYER_MAX_HEALTH), (0.20, 0.92, 0.28), (0.12, 0.12, 0.12))

    draw_text_in_hud(18, 38, "Focus")
    draw_bar_2d(18, 16, 230, 16, focus_meter / FOCUS_MAX, (0.22, 0.70, 1.0), (0.12, 0.12, 0.12))

    if focus_active:
        glColor3f(0.30, 0.82, 1.0)
        draw_text_in_hud(WINDOW_W - 200, WINDOW_H - 28, f"FOCUS {focus_timer:.1f}s")

    if paused and not game_over:
        glColor3f(0.97, 0.95, 0.32)
        draw_text_in_hud(WINDOW_W * 0.43, WINDOW_H * 0.55, "PAUSED")

    if game_over:
        glColor3f(1.0, 0.26, 0.20)
        draw_text_in_hud(WINDOW_W * 0.36, WINDOW_H * 0.58, "GAME OVER")
        glColor3f(0.96, 0.96, 0.96)
        draw_text_in_hud(WINDOW_W * 0.28, WINDOW_H * 0.52, "Press R to restart")

    glColor3f(0.85, 0.86, 0.90)
    draw_text_in_hud(
        WINDOW_W - 430,
        18,
        "A/D or Arrow: Lane | Space/LMB: Shoot | E/RMB: RPG | F: Focus | P: Pause",
        GLUT_BITMAP_HELVETICA_12,
    )

    glPopMatrix()
    glMatrixMode(GL_PROJECTION)
    glPopMatrix()
    glMatrixMode(GL_MODELVIEW)


# ---------------------------
# GLUT callbacks
# ---------------------------
def setupCamera():
    glMatrixMode(GL_PROJECTION)
    glLoadIdentity()
    aspect = WINDOW_W / float(max(1, WINDOW_H))
    gluPerspective(FOV_Y, aspect, 0.1, 2200.0)

    glMatrixMode(GL_MODELVIEW)
    glLoadIdentity()

    look_x = player_x * 0.92
    look_y = 14.0
    look_z = player_z + 72.0
    gluLookAt(camera_x, camera_y, camera_z, look_x, look_y, look_z, 0.0, 1.0, 0.0)


def keyboardListener(key, _x, _y):
    global paused

    k = key.lower()
    if k == b"d":
        shift_lane(-1)
    elif k == b"a":
        shift_lane(1)
    elif k == b" ":
        fire_bullet()
    elif k == b"e":
        fire_rpg()
    elif k == b"f":
        activate_focus()
    elif k == b"p":
        if not game_over:
            paused = not paused
    elif k == b"r":
        reset_game()
    elif k == b"\x1b":
        raise SystemExit


def specialKeyListener(key, _x, _y):
    if key == GLUT_KEY_LEFT:
        shift_lane(-1)
    elif key == GLUT_KEY_RIGHT:
        shift_lane(1)


def mouseListener(button, state, _x, _y):
    if state != GLUT_DOWN:
        return
    if button == GLUT_LEFT_BUTTON:
        fire_bullet()
    elif button == GLUT_RIGHT_BUTTON:
        fire_rpg()


def idle():
    global last_frame_time

    now = current_time_sec()
    dt = now - last_frame_time
    last_frame_time = now
    dt = clamp(dt, 0.0, 0.05)

    update_game(dt)
    glutPostRedisplay()


def showScreen():
    glClear(GL_COLOR_BUFFER_BIT | GL_DEPTH_BUFFER_BIT)
    glLoadIdentity()
    glViewport(0, 0, WINDOW_W, WINDOW_H)

    setupCamera()
    draw_track()

    visible_obstacles = [
        obs
        for obs in obstacles
        if player_z - TRACK_VIEW_BEHIND <= obs["z"] <= player_z + TRACK_VIEW_AHEAD + 80
    ]
    visible_bullets = [
        b
        for b in bullets
        if player_z - TRACK_VIEW_BEHIND <= b["z"] <= player_z + TRACK_VIEW_AHEAD + 80
    ]
    visible_rockets = [
        rocket
        for rocket in rpg_projectiles
        if player_z - TRACK_VIEW_BEHIND <= rocket["z"] <= player_z + TRACK_VIEW_AHEAD + 120
    ]
    visible_powerups = [
        p
        for p in powerups
        if player_z - TRACK_VIEW_BEHIND <= p["z"] <= player_z + TRACK_VIEW_AHEAD + 80
    ]

    # No explicit depth-test calls, so draw far to near for stable overlap.
    visible_obstacles.sort(key=lambda o: o["z"], reverse=True)
    visible_bullets.sort(key=lambda b: b["z"], reverse=True)
    visible_rockets.sort(key=lambda r: r["z"], reverse=True)
    visible_powerups.sort(key=lambda p: p["z"], reverse=True)

    for obs in visible_obstacles:
        draw_obstacle(obs)

    for b in visible_bullets:
        draw_bullet(b)

    for rocket in visible_rockets:
        draw_rpg(rocket)

    for p in visible_powerups:
        draw_powerup(p)

    draw_player()
    draw_hud()

    glutSwapBuffers()


# ---------------------------
# Main
# ---------------------------
def main():
    glutInit()
    glutInitDisplayMode(GLUT_DOUBLE | GLUT_RGB | GLUT_DEPTH)
    glutInitWindowSize(WINDOW_W, WINDOW_H)
    glutInitWindowPosition(80, 40)
    glutCreateWindow(b"Tactical Runner 3D")

    reset_game()

    glutDisplayFunc(showScreen)
    glutKeyboardFunc(keyboardListener)
    glutSpecialFunc(specialKeyListener)
    glutMouseFunc(mouseListener)
    glutIdleFunc(idle)
    glutMainLoop()


if __name__ == "__main__":
    main()
