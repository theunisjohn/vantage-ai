<script lang="ts">
  import { dashboardMenu } from '$lib/mock/admin-journey';
  import logo from '$lib/assets/vantage_logo2.png';
</script>

<div class="app-shell">
  <aside class="left-rail">
    <div class="stack-4">
      <div style="display:flex;align-items:center;gap:12px;min-height:64px;">
        <img src={logo} alt="Vantage logo" style="width:38px;height:38px;object-fit:contain;" />
        <div class="stack-2">
          <strong>Vantage</strong>
          <span class="muted">Admin cockpit</span>
        </div>
      </div>
      <span class="pill accent">New</span>
    </div>

    <div class="stack-4">
      {#each dashboardMenu as group, index}
        <section class="stack-2">
          <div class="nav-item {index === 0 ? 'active' : ''}">
            <img class="menu-icon" src={group.icon} alt="" />
            <strong>{group.label}</strong>
          </div>
          <div class="nav-list" style="padding-left:30px;">
            {#each group.items as item}
              <div class="nav-item" style="min-height:30px;padding-top:4px;padding-bottom:4px;">
                <span>{item}</span>
              </div>
            {/each}
          </div>
        </section>
      {/each}
    </div>

    <div class="subtle-card" style="padding:16px;">
      <p class="eyebrow">Conversations</p>
      <div class="stack-2 muted">
        <span>Platform setup</span>
        <span>Provider review</span>
      </div>
    </div>
  </aside>

  <div>
    <header class="top-bar">
      <div class="muted">Admin Dashboard</div>
      <div style="display:flex;align-items:center;gap:16px;">
        <a class="ghost-button" href="/setup/providers/completion">AI providers</a>
        <span class="muted">EN</span>
        <div class="pill">Admin</div>
      </div>
    </header>
    <main class="main-canvas">
      <slot />
    </main>
  </div>
</div>
