package com.nfse.saas.security;

import com.nfse.saas.models.auth.Tenant;
import com.nfse.saas.models.auth.User;
import com.nfse.saas.repositories.auth.TenantRepository;
import com.nfse.saas.repositories.auth.UserRepository;
import io.jsonwebtoken.JwtException;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.MediaType;
import org.springframework.lang.NonNull;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.web.authentication.WebAuthenticationDetailsSource;
import org.springframework.util.StringUtils;
import org.springframework.web.filter.OncePerRequestFilter;

import java.io.IOException;
import java.util.Optional;

public class AuthTokenFilter extends OncePerRequestFilter {

    @Autowired
    private JwtUtils jwtUtils;

    @Autowired
    private UserRepository userRepository;

    @Autowired
    private TenantRepository tenantRepository;

    @Override
    protected void doFilterInternal(
            @NonNull HttpServletRequest request,
            @NonNull HttpServletResponse response,
            @NonNull FilterChain filterChain
    ) throws ServletException, IOException {
        String headerAuth = request.getHeader("Authorization");
        if (!StringUtils.hasText(headerAuth)) {
            filterChain.doFilter(request, response);
            return;
        }
        if (!headerAuth.startsWith("Bearer ")) {
            writeJsonError(response, HttpServletResponse.SC_UNAUTHORIZED, "Credenciais de autenticação inválidas.");
            return;
        }

        String jwt = headerAuth.substring(7).trim();
        JwtUtils.ParsedAccessToken parsed;
        try {
            parsed = jwtUtils.parseAndValidateAccessToken(jwt);
        } catch (JwtException | IllegalArgumentException e) {
            SecurityContextHolder.clearContext();
            writeJsonError(response, HttpServletResponse.SC_UNAUTHORIZED, "Token de acesso inválido ou expirado.");
            return;
        }

        Optional<User> userOpt = userRepository.findById(parsed.userId());
        if (userOpt.isEmpty()) {
            SecurityContextHolder.clearContext();
            writeJsonError(response, HttpServletResponse.SC_UNAUTHORIZED, "Usuário do token não encontrado.");
            return;
        }

        User user = userOpt.get();
        if (!Boolean.TRUE.equals(user.getIsActive())) {
            SecurityContextHolder.clearContext();
            writeJsonError(response, HttpServletResponse.SC_FORBIDDEN, "Usuário inativo.");
            return;
        }

        if (user.getTenantId() == null || parsed.tenantId() == null || !user.getTenantId().equals(parsed.tenantId())) {
            SecurityContextHolder.clearContext();
            writeJsonError(response, HttpServletResponse.SC_FORBIDDEN, "Token incompatível com a organização do usuário.");
            return;
        }

        Optional<Tenant> tenantOpt = tenantRepository.findById(user.getTenantId());
        if (tenantOpt.isEmpty() || !Boolean.TRUE.equals(tenantOpt.get().getIsActive())) {
            SecurityContextHolder.clearContext();
            writeJsonError(response, HttpServletResponse.SC_FORBIDDEN, "Organização inativa.");
            return;
        }

        UserDetailsImpl userDetails = UserDetailsImpl.build(user);
        UsernamePasswordAuthenticationToken authentication = new UsernamePasswordAuthenticationToken(
                userDetails, null, userDetails.getAuthorities());
        authentication.setDetails(new WebAuthenticationDetailsSource().buildDetails(request));
        SecurityContextHolder.getContext().setAuthentication(authentication);

        filterChain.doFilter(request, response);
    }

    private static void writeJsonError(HttpServletResponse response, int status, String detail) throws IOException {
        response.setStatus(status);
        response.setContentType(MediaType.APPLICATION_JSON_VALUE);
        response.setCharacterEncoding("UTF-8");
        response.getWriter().write("{\"detail\":\"" + detail.replace("\"", "\\\"") + "\"}");
    }
}
