#!/usr/bin/env node

/**
 * xiaohongshu-mcp-server 启动脚本
 *
 * 功能：
 * 1. 使用本地 MCP 二进制文件
 * 2. 启动并等待 MCP server 就绪
 * 3. 支持登录功能（--login 参数）
 */

const { spawn } = require('child_process');
const http = require('http');
const path = require('path');

const MCP_PORT = process.env.MCP_PORT || 18060;
const MCP_HOST = '127.0.0.1';
const CHECK_INTERVAL = 1000; // 1秒检查一次
const MAX_WAIT = 30000; // 最多等待30秒

// 默认 MCP 二进制文件路径（项目目录）
const DEFAULT_MCP_PATH = path.join(__dirname, 'xiaohongshu-mcp-darwin-arm64');
// 默认登录二进制文件路径（项目目录）
const DEFAULT_LOGIN_PATH = path.join(__dirname, 'xiaohongshu-login-darwin-arm64');

function checkMcpServerReady() {
    return new Promise((resolve, reject) => {
        const req = http.get(`http://${MCP_HOST}:${MCP_PORT}/mcp`, (res) => {
            // 只要能连接上就认为就绪
            resolve(true);
        });

        req.on('error', (err) => {
            if (err.code === 'ECONNREFUSED') {
                resolve(false);
            } else {
                reject(err);
            }
        });

        req.setTimeout(2000, () => {
            req.destroy();
            resolve(false);
        });
    });
}

async function waitForMcpServer(maxWait = MAX_WAIT) {
    const startTime = Date.now();

    while (Date.now() - startTime < maxWait) {
        try {
            const ready = await checkMcpServerReady();
            if (ready) {
                console.log(`[MCP Server] 已就绪 (${MCP_HOST}:${MCP_PORT})`);
                return true;
            }
        } catch (err) {
            // 忽略连接错误，继续等待
        }

        process.stdout.write('.');
        await new Promise(resolve => setTimeout(resolve, CHECK_INTERVAL));
    }

    console.log('\n[MCP Server] 等待超时');
    return false;
}

async function runLogin(loginPath) {
    console.log('[Login] 正在启动登录流程...');

    const loginProcess = spawn(loginPath, {
        stdio: ['pipe', 'pipe', 'pipe'],
    });

    return new Promise((resolve, reject) => {
        loginProcess.stdout.on('data', (data) => {
            process.stdout.write(`[Login] ${data}`);
        });

        loginProcess.stderr.on('data', (data) => {
            process.stderr.write(`[Login Output] ${data}`);
        });

        loginProcess.on('error', (err) => {
            reject(err);
        });

        loginProcess.on('exit', (code) => {
            if (code === 0) {
                console.log('[Login] 登录成功！\n');
                resolve(true);
            } else {
                console.log(`[Login] 登录退出，退出码: ${code}\n`);
                resolve(false);
            }
        });
    });
}

async function main() {
    // 检查是否需要登录
    const doLogin = process.argv.includes('--login');

    // 获取登录二进制路径
    const loginPath = process.env.LOGIN_BINARY_PATH || DEFAULT_LOGIN_PATH;

    if (doLogin) {
        if (!require('fs').existsSync(loginPath)) {
            console.error(`[Login] 错误: 找不到登录文件 ${loginPath}`);
            console.error(`请确保 xiaohongshu-login-darwin-arm64 文件存在，或设置 LOGIN_BINARY_PATH 环境变量`);
            process.exit(1);
        }
        await runLogin(loginPath);
        return;
    }

    // 获取 MCP 二进制路径
    const mcpPath = process.env.MCP_BINARY_PATH || DEFAULT_MCP_PATH;

    console.log(`[MCP Server] 正在启动...`);
    console.log(`[MCP Server] 二进制文件: ${mcpPath}`);

    if (!require('fs').existsSync(mcpPath)) {
        console.error(`[MCP Server] 错误: 找不到二进制文件 ${mcpPath}`);
        console.error(`请确保 xiaohongshu-mcp-darwin-arm64 文件存在，或设置 MCP_BINARY_PATH 环境变量`);
        process.exit(1);
    }

    // 使用本地二进制文件运行 MCP server
    const mcpProcess = spawn(mcpPath, {
        stdio: ['pipe', 'pipe', 'pipe'],
        env: {
            ...process.env,
            PORT: MCP_PORT
        }
    });

    mcpProcess.stdout.on('data', (data) => {
        process.stdout.write(`[MCP Server] ${data}`);
    });

    mcpProcess.stderr.on('data', (data) => {
        process.stderr.write(`[MCP Server Error] ${data}`);
    });

    mcpProcess.on('error', (err) => {
        console.error('[MCP Server] 启动失败:', err.message);
        process.exit(1);
    });

    mcpProcess.on('exit', (code) => {
        if (code !== 0 && code !== null) {
            console.log(`[MCP Server] 进程退出，退出码: ${code}`);
        }
    });

    // 处理进程终止信号
    process.on('SIGINT', () => {
        console.log('\n[MCP Server] 正在关闭...');
        mcpProcess.kill('SIGINT');
        process.exit(0);
    });

    process.on('SIGTERM', () => {
        console.log('\n[MCP Server] 正在关闭...');
        mcpProcess.kill('SIGTERM');
        process.exit(0);
    });

    // 等待 MCP server 就绪
    console.log('[MCP Server] 等待服务就绪');
    waitForMcpServer().then((ready) => {
        if (ready) {
            console.log('[MCP Server] 启动成功！\n');
        } else {
            console.log('[MCP Server] 警告: 服务可能未就绪，继续运行...\n');
        }
    });
}

main();
