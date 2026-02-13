#!/usr/bin/env node

/**
 * xiaohongshu-mcp-server 启动脚本
 *
 * 功能：
 * 1. 支持多平台 (darwin-arm64, linux-amd64)
 * 2. 自动检测平台并选择对应二进制
 * 3. 支持登录功能（--login 参数）
 * 4. 支持 token 目录配置
 */

const { spawn } = require('child_process');
const fs = require('fs');
const http = require('http');
const os = require('os');
const path = require('path');

const MCP_PORT = process.env.MCP_PORT || 18060;
const MCP_HOST = '127.0.0.1';
const CHECK_INTERVAL = 1000; // 1秒检查一次
const MAX_WAIT = 30000; // 最多等待30秒

// 平台检测
const platform = os.platform(); // 'darwin', 'linux', 'win32'
const arch = os.arch(); // 'arm64', 'x64', 'amd64'

// 根据平台选择二进制文件名
function getBinaryName(prefix) {
    // darwin arm64
    if (platform === 'darwin' && (arch === 'arm64' || arch === 'aarch64')) {
        return `${prefix}-darwin-arm64`;
    }
    // linux x86_64 / amd64
    if (platform === 'linux' && (arch === 'x64' || arch === 'amd64' || arch === 'x86_64')) {
        return `${prefix}-linux-amd64`;
    }
    // linux arm64
    if (platform === 'linux' && (arch === 'arm64' || arch === 'aarch64')) {
        return `${prefix}-linux-arm64`;
    }
    // windows x64
    if (platform === 'win32' && (arch === 'x64' || arch === 'amd64')) {
        return `${prefix}-windows-amd64.exe`;
    }

    throw new Error(`不支持的平台: ${platform}-${arch}`);
}

// 默认路径
const DEFAULT_MCP_NAME = getBinaryName('xiaohongshu-mcp');
const DEFAULT_LOGIN_NAME = getBinaryName('xiaohongshu-login');
const DEFAULT_MCP_PATH = path.join(__dirname, DEFAULT_MCP_NAME);
const DEFAULT_LOGIN_PATH = path.join(__dirname, DEFAULT_LOGIN_NAME);

// Token 目录（默认当前目录，可通过环境变量覆盖）
const TOKEN_DIR = process.env.TOKEN_DIR || __dirname;

function checkMcpServerReady() {
    return new Promise((resolve, reject) => {
        const req = http.get(`http://${MCP_HOST}:${MCP_PORT}/mcp`, (res) => {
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
    console.log(`[Login] Token 目录: ${TOKEN_DIR}`);
    console.log('[Login] 请扫描二维码完成登录\n');

    const loginProcess = spawn(loginPath, {
        stdio: ['pipe', 'pipe', 'pipe'],
        env: {
            ...process.env,
            TOKEN_DIR: TOKEN_DIR  // 传递 token 目录
        }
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
                console.log('[Login] 登录成功！');
                console.log(`[Login] Token 已保存至: ${TOKEN_DIR}`);
                resolve(true);
            } else {
                console.log(`[Login] 登录退出，退出码: ${code}`);
                resolve(false);
            }
        });
    });
}

async function main() {
    console.log(`[Info] 检测到平台: ${platform}-${arch}`);
    console.log(`[Info] MCP 二进制: ${DEFAULT_MCP_NAME}`);
    console.log(`[Info] 登录二进制: ${DEFAULT_LOGIN_NAME}`);
    console.log(`[Info] Token 目录: ${TOKEN_DIR}\n`);

    // 检查是否需要登录
    const doLogin = process.argv.includes('--login');

    // 获取登录二进制路径
    const loginPath = process.env.LOGIN_BINARY_PATH || DEFAULT_LOGIN_PATH;

    if (doLogin) {
        if (!fs.existsSync(loginPath)) {
            console.error(`[Login] 错误: 找不到登录文件 ${loginPath}`);
            console.error(`请确保 ${DEFAULT_LOGIN_NAME} 文件存在，或设置 LOGIN_BINARY_PATH 环境变量`);
            process.exit(1);
        }
        await runLogin(loginPath);
        return;
    }

    // 获取 MCP 二进制路径
    const mcpPath = process.env.MCP_BINARY_PATH || DEFAULT_MCP_PATH;

    console.log(`[MCP Server] 正在启动...`);
    console.log(`[MCP Server] 二进制文件: ${mcpPath}`);

    if (!fs.existsSync(mcpPath)) {
        console.error(`[MCP Server] 错误: 找不到二进制文件 ${mcpPath}`);
        console.error(`请确保 ${DEFAULT_MCP_NAME} 文件存在，或设置 MCP_BINARY_PATH 环境变量`);
        process.exit(1);
    }

    // 检查 token 是否存在
    const tokenFiles = ['cookies.json', 'token.json', 'session.json'].filter(f =>
        fs.existsSync(path.join(TOKEN_DIR, f))
    );
    if (tokenFiles.length === 0) {
        console.warn(`[MCP Server] 警告: Token 目录 ${TOKEN_DIR} 中未找到登录文件`);
        console.warn('[MCP Server] 请先运行: node mcp_server.js --login');
    }

    // 使用本地二进制文件运行 MCP server
    const mcpProcess = spawn(mcpPath, {
        stdio: ['pipe', 'pipe', 'pipe'],
        env: {
            ...process.env,
            PORT: MCP_PORT,
            TOKEN_DIR: TOKEN_DIR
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
