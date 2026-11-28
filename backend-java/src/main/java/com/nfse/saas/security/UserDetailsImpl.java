package com.nfse.saas.security;

import com.nfse.saas.models.auth.User;
import org.springframework.security.core.GrantedAuthority;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.security.core.userdetails.UserDetails;

import java.util.ArrayList;
import java.util.Collection;
import java.util.List;

public class UserDetailsImpl implements UserDetails {
    private static final long serialVersionUID = 1L;

    private final Long id;
    private final Long tenantId;
    private final String username;
    private final String password;
    private final String role;
    private final boolean active;
    private final boolean superuser;

    public UserDetailsImpl(
            Long id,
            Long tenantId,
            String username,
            String password,
            String role,
            boolean active,
            boolean superuser
    ) {
        this.id = id;
        this.tenantId = tenantId;
        this.username = username;
        this.password = password;
        this.role = (role != null && !role.isBlank()) ? role.trim().toUpperCase() : "MEMBER";
        this.active = active;
        this.superuser = superuser;
    }

    public static UserDetailsImpl build(User user) {
        return new UserDetailsImpl(
                user.getId(),
                user.getTenantId(),
                user.getEmail(),
                user.getHashedPassword(),
                user.getRole(),
                Boolean.TRUE.equals(user.getIsActive()),
                Boolean.TRUE.equals(user.getIsSuperuser())
        );
    }

    public Long getId() { return id; }
    public Long getTenantId() { return tenantId; }
    public String getRole() { return role; }
    public boolean isSuperuser() { return superuser; }
    public boolean isTenantAdmin() {
        return superuser || "TENANT_ADMIN".equalsIgnoreCase(role);
    }

    @Override
    public Collection<? extends GrantedAuthority> getAuthorities() {
        List<GrantedAuthority> authorities = new ArrayList<>();
        authorities.add(new SimpleGrantedAuthority("ROLE_" + role));
        if (superuser) {
            authorities.add(new SimpleGrantedAuthority("ROLE_SUPERUSER"));
        }
        return authorities;
    }

    @Override
    public String getPassword() { return password; }

    @Override
    public String getUsername() { return username; }

    @Override
    public boolean isAccountNonExpired() { return true; }

    @Override
    public boolean isAccountNonLocked() { return true; }

    @Override
    public boolean isCredentialsNonExpired() { return true; }

    @Override
    public boolean isEnabled() { return active; }
}
